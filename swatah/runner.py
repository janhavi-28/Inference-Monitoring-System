"""Secure model runner for an edge device.

Order of checks before any inference happens:
  1. model signature must verify against the swatah.ai public key
  2. the device's license must be valid according to the cloud
Then it runs the model, meters every inference, and reports usage.

Exit codes: 0 ok | 2 bad/missing signature | 3 invalid license | 4 cloud unreachable
"""
import argparse
import sys

import numpy as np
import requests

from . import config
from .logger import InferenceLogger
from .signing import verify_file


def check_license(cloud_url, api_key, device_id, license_key):
    """Returns 'valid', 'invalid' or 'unreachable'."""
    try:
        r = requests.post(f"{cloud_url}/license/validate", timeout=10,
                          json={"device_id": device_id, "license_key": license_key},
                          headers={"Authorization": f"Bearer {api_key}"})
    except requests.RequestException:
        return "unreachable"
    return "valid" if r.status_code == 200 else "invalid"


def run(model, sig, pubkey, device_id, license_key, runs, cloud_url, api_key, log_file):
    if not verify_file(model, pubkey, sig):
        print("Signature verification FAILED. Unauthorized model, aborting execution.")
        return 2
    print("Model signature verified.")

    status = check_license(cloud_url, api_key, device_id, license_key)
    if status == "unreachable":
        print("Cannot reach cloud to validate license, aborting.")
        return 4
    if status == "invalid":
        print("License invalid for this device, aborting execution.")
        return 3
    print("License valid.")

    import onnxruntime as ort  # imported late so signature/license failures stay fast

    sess = ort.InferenceSession(model)
    inp = sess.get_inputs()[0]
    shape = [d if isinstance(d, int) else 1 for d in inp.shape]
    logger = InferenceLogger(device_id, license_key, log_file)
    for _ in range(runs):
        x = np.random.randn(*shape).astype(np.float32)
        out = sess.run(None, {inp.name: x})[0]
        logger.log_inference()
    print(f"Ran {runs} inferences; predicted class of last run: {int(out.argmax())}")

    if logger.send_to_cloud(cloud_url, api_key):
        print("Usage reported to cloud.")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="Run a signed model on an edge device")
    p.add_argument("--model", default=str(config.MODEL_PATH))
    p.add_argument("--sig", default=str(config.SIG_PATH))
    p.add_argument("--pubkey", default=str(config.PUBLIC_KEY))
    p.add_argument("--device-id", required=True)
    p.add_argument("--license-key", required=True)
    p.add_argument("--runs", type=int, default=10)
    p.add_argument("--cloud-url", default=config.CLOUD_URL)
    p.add_argument("--api-key", default=config.API_KEY)
    p.add_argument("--log-file", default="inference_log.json")
    a = p.parse_args(argv)
    sys.exit(run(a.model, a.sig, a.pubkey, a.device_id, a.license_key, a.runs,
                 a.cloud_url, a.api_key, a.log_file))


if __name__ == "__main__":
    main()
