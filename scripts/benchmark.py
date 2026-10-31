"""Benchmark the whole pipeline and write results/benchmark_results.md.

Prereqs (see README): model generated + signed, cloud API running, devices registered.

    python scripts/benchmark.py                       # 12 devices x 100 requests
    python scripts/benchmark.py --devices 12 --requests 250
"""
import _path  # noqa: F401
import argparse
import json
import platform
import shutil
import statistics
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import numpy as np
import requests

from swatah import config
from swatah.signing import verify_file


def pct(values, p):
    s = sorted(values)
    return s[min(len(s) - 1, int(len(s) * p / 100))]


def total_inferences(url, headers):
    return requests.get(f"{url}/api/summary", headers=headers, timeout=10).json()["total_inferences"]


def device_worker(job):
    url, headers, device_id, license_key, n = job
    lat, errors = [], 0
    s = requests.Session()
    for _ in range(n):
        t = time.perf_counter()
        try:
            r = s.post(f"{url}/usage", headers=headers, timeout=10,
                       json={"device_id": device_id, "license_key": license_key, "inferences": 1})
            if r.status_code != 200:
                errors += 1
        except requests.RequestException:
            errors += 1
        lat.append((time.perf_counter() - t) * 1000)
    return lat, errors


def bench_api(url, api_key, devices, n):
    licenses = json.loads(config.LICENSES_JSON.read_text())
    ids = sorted(licenses)[:devices]
    if len(ids) < devices:
        raise SystemExit(f"Only {len(ids)} devices registered; run scripts/register_devices.py --count {devices}")
    headers = {"Authorization": f"Bearer {api_key}"}
    before = total_inferences(url, headers)
    jobs = [(url, headers, d, licenses[d], n) for d in ids]
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=devices) as pool:
        results = list(pool.map(device_worker, jobs))
    elapsed = time.perf_counter() - t0
    after = total_inferences(url, headers)
    lat = [x for r in results for x in r[0]]
    errors = sum(r[1] for r in results)
    expected = devices * n
    return {
        "devices": devices, "requests": len(lat), "errors": errors, "duration_s": round(elapsed, 2),
        "throughput_rps": round(len(lat) / elapsed, 1),
        "lat_mean_ms": round(statistics.mean(lat), 1), "lat_p50_ms": round(pct(lat, 50), 1),
        "lat_p95_ms": round(pct(lat, 95), 1), "lat_p99_ms": round(pct(lat, 99), 1),
        "expected_total": expected, "recorded_total": after - before,
        "lost_events": expected - (after - before),
    }


def bench_onnx(runs=300):
    import onnxruntime as ort
    sess = ort.InferenceSession(str(config.MODEL_PATH))
    inp = sess.get_inputs()[0]
    shape = [d if isinstance(d, int) else 1 for d in inp.shape]
    x = np.random.randn(*shape).astype(np.float32)
    for _ in range(20):
        sess.run(None, {inp.name: x})
    times = []
    for _ in range(runs):
        t = time.perf_counter()
        sess.run(None, {inp.name: x})
        times.append((time.perf_counter() - t) * 1000)
    mean = statistics.mean(times)
    return {"runs": runs, "mean_ms": round(mean, 3), "p95_ms": round(pct(times, 95), 3),
            "inferences_per_s": round(1000 / mean)}


def bench_signature(runs=100):
    times = []
    for _ in range(runs):
        t = time.perf_counter()
        ok = verify_file(config.MODEL_PATH, config.PUBLIC_KEY, config.SIG_PATH)
        times.append((time.perf_counter() - t) * 1000)
        assert ok, "signature failed to verify"
    out = {"runs": runs, "mean_ms": round(statistics.mean(times), 2), "p95_ms": round(pct(times, 95), 2)}
    # tamper test
    data = config.MODEL_PATH.read_bytes()
    tampered = config.MODEL_PATH.with_name("tampered_model.onnx")
    tampered.write_bytes(data + b"\x00")
    out["tampered_rejected"] = not verify_file(tampered, config.PUBLIC_KEY, config.SIG_PATH)
    tampered.unlink()
    if shutil.which("openssl"):
        cmd = ["openssl", "dgst", "-sha256", "-verify", str(config.PUBLIC_KEY),
               "-signature", str(config.SIG_PATH), str(config.MODEL_PATH)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        out["openssl_cross_check"] = "Verified OK" in r.stdout
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=config.CLOUD_URL)
    ap.add_argument("--api-key", default=config.API_KEY)
    ap.add_argument("--devices", type=int, default=12)
    ap.add_argument("--requests", type=int, default=100)
    a = ap.parse_args()

    print("Running API load test...")
    api = bench_api(a.url, a.api_key, a.devices, a.requests)
    print("Timing ONNX inference...")
    onnx_r = bench_onnx()
    print("Timing signature verification...")
    sig = bench_signature()

    md = f"""# Benchmark results

Run on {datetime.now():%Y-%m-%d %H:%M}, {platform.system()} {platform.release()}, Python {platform.python_version()}
(Flask development server + SQLite, everything on one machine, so treat these as prototype numbers.)

| Metric | Result |
|---|---|
| Simulated edge devices (concurrent) | {api['devices']} |
| Usage reports sent | {api['requests']} |
| Throughput | {api['throughput_rps']} req/s |
| API latency p50 / p95 / p99 | {api['lat_p50_ms']} / {api['lat_p95_ms']} / {api['lat_p99_ms']} ms |
| Failed requests | {api['errors']} |
| Events recorded vs. sent | {api['recorded_total']} / {api['expected_total']} (lost: {api['lost_events']}) |
| ONNX inference (mean / p95) | {onnx_r['mean_ms']} / {onnx_r['p95_ms']} ms (~{onnx_r['inferences_per_s']} inferences/s, single thread) |
| Signature verification (mean / p95) | {sig['mean_ms']} / {sig['p95_ms']} ms |
| Tampered model rejected | {sig['tampered_rejected']} |
| OpenSSL CLI verifies the Python-made signature | {sig.get('openssl_cross_check', 'openssl not found')} |
"""
    out = config.ROOT / "results" / "benchmark_results.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(md)
    print("\n" + md)
    print(f"Saved to {out}")


if __name__ == "__main__":
    main()
