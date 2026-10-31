"""Edge-side inference metering.

Counts inferences locally (survives restarts and offline periods) and reports
them to the cloud API. Pending counts are only cleared after the cloud
acknowledges them, so nothing is lost if the network is down.
"""
import json
import os
import tempfile
from datetime import datetime, timezone

import requests


class InferenceLogger:
    def __init__(self, device_id, license_key, log_file="inference_log.json"):
        self.device_id = device_id
        self.license_key = license_key
        self.log_file = log_file
        self.state = {"device_id": device_id, "license_key": license_key,
                      "pending": 0, "lifetime": 0, "last_logged": None}
        self._load()

    def _load(self):
        if not os.path.exists(self.log_file):
            self._save()
            return
        try:
            with open(self.log_file) as f:
                saved = json.load(f)
            self.state.update({k: saved[k] for k in ("pending", "lifetime", "last_logged") if k in saved})
        except (json.JSONDecodeError, OSError):
            print("Warning: log file corrupted, starting fresh.")
            self._save()

    def _save(self):
        d = os.path.dirname(os.path.abspath(self.log_file))
        fd, tmp = tempfile.mkstemp(dir=d)
        with os.fdopen(fd, "w") as f:
            json.dump(self.state, f, indent=2)
        os.replace(tmp, self.log_file)  # atomic: no half-written log on crash

    def log_inference(self, count=1):
        self.state["pending"] += count
        self.state["lifetime"] += count
        self.state["last_logged"] = datetime.now(timezone.utc).isoformat()
        self._save()

    @property
    def pending(self):
        return self.state["pending"]

    def send_to_cloud(self, cloud_url, api_key, timeout=10):
        """POST pending counts. Returns True on success; keeps the buffer on failure."""
        if self.pending == 0:
            return True
        payload = {"device_id": self.device_id, "license_key": self.license_key,
                   "inferences": self.pending}
        try:
            r = requests.post(f"{cloud_url}/usage", json=payload, timeout=timeout,
                              headers={"Authorization": f"Bearer {api_key}"})
        except requests.RequestException as e:
            print(f"[offline] could not reach cloud, keeping {self.pending} pending: {e}")
            return False
        if r.status_code == 200:
            self.state["pending"] = 0
            self._save()
            return True
        print(f"[error] cloud rejected usage report: {r.status_code} {r.text}")
        return False
