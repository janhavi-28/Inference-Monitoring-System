# Benchmark results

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
| OpenSSL CLI verifies the Python-made signature | openssl not found |
