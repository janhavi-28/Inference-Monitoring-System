import subprocess
import shutil

import numpy as np
import pytest

from swatah import signing
from swatah.cloud import create_app, register_license
from swatah.model_gen import build_model

API_KEY = "test-key"
AUTH = {"Authorization": f"Bearer {API_KEY}"}


@pytest.fixture()
def env(tmp_path):
    db = str(tmp_path / "t.db")
    app = create_app(db, API_KEY)
    key = register_license(db, "device_01")
    model = tmp_path / "model.onnx"
    build_model(model)
    signing.generate_keys(tmp_path / "priv.pem", tmp_path / "pub.pem")
    signing.sign_file(model, tmp_path / "priv.pem", tmp_path / "model.sig")
    return {"client": app.test_client(), "license": key, "model": model, "tmp": tmp_path}


def test_model_runs(env):
    import onnxruntime as ort
    s = ort.InferenceSession(str(env["model"]))
    out = s.run(None, {"input": np.random.randn(2, 3, 32, 32).astype(np.float32)})[0]
    assert out.shape == (2, 10)
    assert np.allclose(out.sum(axis=1), 1, atol=1e-4)


def test_signature_ok_and_tamper_rejected(env):
    t = env["tmp"]
    assert signing.verify_file(env["model"], t / "pub.pem", t / "model.sig")
    env["model"].write_bytes(env["model"].read_bytes() + b"x")
    assert not signing.verify_file(env["model"], t / "pub.pem", t / "model.sig")


@pytest.mark.skipif(not shutil.which("openssl"), reason="openssl not installed")
def test_openssl_accepts_python_signature(env):
    t = env["tmp"]
    r = subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(t / "pub.pem"),
                        "-signature", str(t / "model.sig"), str(env["model"])],
                       capture_output=True, text=True)
    assert "Verified OK" in r.stdout


def test_usage_requires_auth(env):
    r = env["client"].post("/usage", json={"device_id": "device_01", "license_key": env["license"], "inferences": 1})
    assert r.status_code == 401


def test_usage_rejects_bad_license(env):
    r = env["client"].post("/usage", headers=AUTH,
                           json={"device_id": "device_01", "license_key": "LIC-FAKE", "inferences": 1})
    assert r.status_code == 403


def test_usage_rejects_bad_payload(env):
    for bad in (0, -5, "10", None, True):
        r = env["client"].post("/usage", headers=AUTH,
                               json={"device_id": "device_01", "license_key": env["license"], "inferences": bad})
        assert r.status_code == 400


def test_usage_aggregates_and_bills(env):
    c = env["client"]
    for n in (10, 5, 1000):
        r = c.post("/usage", headers=AUTH,
                   json={"device_id": "device_01", "license_key": env["license"], "inferences": n})
        assert r.status_code == 200
    s = c.get("/api/summary").get_json()
    assert s["total_inferences"] == 1015
    assert s["devices"][0]["inferences"] == 1015
    assert s["total_charge"] == round(1015 / 1000 * s["price_per_1000"], 4)
    assert b"device_01" in c.get("/dashboard").data


def test_license_validate(env):
    c = env["client"]
    ok = c.post("/license/validate", headers=AUTH, json={"device_id": "device_01", "license_key": env["license"]})
    bad = c.post("/license/validate", headers=AUTH, json={"device_id": "device_02", "license_key": env["license"]})
    assert ok.status_code == 200 and bad.status_code == 403


def test_offline_buffer_keeps_pending_and_survives_restart(tmp_path):
    from swatah.logger import InferenceLogger
    log = tmp_path / "log.json"
    lg = InferenceLogger("device_01", "LIC-X", str(log))
    lg.log_inference(5)
    assert lg.send_to_cloud("http://127.0.0.1:1", "k", timeout=1) is False  # cloud unreachable
    assert lg.pending == 5                                                   # nothing lost
    assert InferenceLogger("device_01", "LIC-X", str(log)).pending == 5      # survives restart


def test_demo_mode_seeds_data_and_demo_license_works(tmp_path):
    app = create_app(str(tmp_path / "demo.db"), API_KEY, demo_mode=True)
    c = app.test_client()
    s = c.get("/api/summary").get_json()
    assert len(s["devices"]) == 12 and s["total_inferences"] > 0
    ok = c.post("/license/validate", headers=AUTH, json={"device_id": "device_01", "license_key": "LIC-DEMO-01"})
    assert ok.status_code == 200
    assert b"Demo deployment" in c.get("/dashboard").data


def test_demo_seed_does_not_duplicate_on_restart(tmp_path):
    db = str(tmp_path / "demo.db")
    first = create_app(db, API_KEY, demo_mode=True).test_client().get("/api/summary").get_json()["total_inferences"]
    again = create_app(db, API_KEY, demo_mode=True).test_client().get("/api/summary").get_json()["total_inferences"]
    assert first == again


def test_production_refuses_default_api_key(tmp_path, monkeypatch):
    monkeypatch.setenv("SWATAH_ENV", "production")
    monkeypatch.delenv("SWATAH_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        create_app(str(tmp_path / "p.db"))
