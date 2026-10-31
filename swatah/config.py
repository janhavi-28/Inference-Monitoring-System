import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Shared secret that edge devices use to talk to the cloud API (override in real use).
API_KEY = os.getenv("SWATAH_API_KEY", "dev-secret-key")
CLOUD_URL = os.getenv("SWATAH_CLOUD_URL", "http://127.0.0.1:5000")
DB_PATH = os.getenv("SWATAH_DB", str(ROOT / "data" / "usage.db"))
LICENSES_JSON = ROOT / "data" / "licenses.json"
PRICE_PER_1000 = float(os.getenv("SWATAH_PRICE_PER_1000", "2.50"))  # demo billing rate

PRIVATE_KEY = ROOT / "keys" / "private_key.pem"
PUBLIC_KEY = ROOT / "keys" / "public_key.pem"
MODEL_PATH = ROOT / "models" / "model.onnx"
SIG_PATH = ROOT / "models" / "model.sig"
