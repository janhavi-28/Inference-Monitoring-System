# Model Execution Monetization with Model Signing (Edge → Cloud)

A working prototype of usage-based billing for ML models on edge devices, built around the swatah.ai internship assignments.

**What it does**
1. **Model signing:** models are signed with an RSA-2048 / SHA-256 key. An edge device refuses to run any model whose signature doesn't verify (tampered or unauthorized models are blocked).
2. **License enforcement:** each device has a license key. The cloud validates it before the model runs, and rejects usage reports from invalid licenses.
3. **Inference metering:** every inference is counted in a local log on the device (atomic writes, survives restarts and offline periods) and reported to the cloud.
4. **Cloud API + billing dashboard:** a Flask + SQLite service stores usage events, aggregates them per device and per month, and calculates charges at a configurable rate per 1,000 inferences.

```
 Edge device                                     Cloud (Flask + SQLite)
 ┌───────────────────────────┐                  ┌──────────────────────────────┐
 │ 1. verify model signature │                  │ POST /license/validate       │
 │ 2. validate license  ─────┼───── HTTPS ────► │ POST /usage   (Bearer key)   │
 │ 3. run ONNX model         │                  │ GET  /api/summary            │
 │ 4. meter + report usage ──┼────────────────► │ GET  /dashboard  (billing)   │
 └───────────────────────────┘                  └──────────────────────────────┘
```

## Quick start (WSL / Linux / macOS)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. Build a demo ONNX model, generate keys, sign and verify it
python -m swatah.model_gen
python -m swatah.signing keygen
python -m swatah.signing sign
python -m swatah.signing verify          # -> Verified OK

# 2. Start the cloud API (leave running in terminal A)
python -m swatah.cloud

# 3. In terminal B: register demo devices (creates licenses) and run a signed model
python scripts/register_devices.py --count 12
cat data/licenses.json                   # copy the key for device_01
python -m swatah.runner --device-id device_01 --license-key <KEY> --runs 20

# 4. Open the dashboard
#    http://127.0.0.1:5000/dashboard
```

### Try the security checks
```bash
# Tampered model -> blocked (exit code 2)
cp models/model.onnx /tmp/tampered.onnx && echo x >> /tmp/tampered.onnx
python -m swatah.runner --model /tmp/tampered.onnx --device-id device_01 --license-key <KEY>

# Wrong license -> blocked (exit code 3)
python -m swatah.runner --device-id device_01 --license-key LIC-FAKE
```
The same signing works with the plain OpenSSL commands from the assignment (`scripts/sign_with_openssl.sh`), and the tests check that OpenSSL accepts signatures made by the Python code.

## Benchmark
With the API running and devices registered:
```bash
python scripts/benchmark.py --devices 12 --requests 250
```
It simulates concurrent edge devices reporting usage and writes `results/benchmark_results.md` with throughput, p50/p95/p99 latency, failed requests, whether any events were lost, ONNX inference time, signature-verification overhead, and a tamper test.

### My results
Run on 2026-11-01 01:34, Windows 10, Python 3.12.6
(Flask development server + SQLite, everything on one machine, so treat these as prototype numbers.)

| Metric | Result |
|---|---|
| Simulated edge devices (concurrent) | 12 |
| Usage reports sent | 3000 |
| Throughput | 121.0 req/s |
| API latency p50 / p95 / p99 | 76.5 / 184.0 / 224.4 ms |
| Failed requests | 0 |
| Events recorded vs. sent | 3000 / 3000 (lost: 0) |
| ONNX inference (mean / p95) | 0.079 / 0.091 ms (~12686 inferences/s, single thread) |
| Signature verification (mean / p95) | 1.37 / 2.34 ms |
| Tampered model rejected | True |

## Tests
```bash
python -m pytest -q
```
Covers: model runs, signature accepts/rejects tampering, OpenSSL compatibility, API auth, license enforcement, payload validation, aggregation and billing math.

## Project layout
```
swatah/
  signing.py     key generation, sign, verify (CLI: python -m swatah.signing ...)
  model_gen.py   builds a small CNN as ONNX (random weights, for pipeline testing)
  logger.py      edge-side inference metering + cloud reporting with offline buffer
  runner.py      secure runner: verify signature -> validate license -> infer -> report
  cloud.py       Flask API + SQLite + dashboard data
  templates/dashboard.html
scripts/         register_devices.py, benchmark.py, sign_with_openssl.sh
tests/           pytest suite
```

## Limitations (be upfront about these)
- Prototype: Flask's development server and SQLite on one machine. Benchmark numbers reflect that, not a production deployment.
- The demo model has random weights; swap in a trained model (e.g. converted with `tf2onnx`) and sign it the same way.
- One shared API key and one RSA key pair. A real system would use per-device credentials, TLS, key rotation and a managed database.
- The signature check happens in application code. It stops unauthorized models from being run by this runner, but doesn't replace secure boot or a hardware root of trust.
- The runner requires the cloud to be reachable to validate the license (strict mode); an offline grace period would be a sensible extension.

## Ideas to extend
Run it on a Raspberry Pi / Jetson, replace SQLite with PostgreSQL, serve with gunicorn behind HTTPS, add per-device API keys, add key rotation, containerize with Docker.
