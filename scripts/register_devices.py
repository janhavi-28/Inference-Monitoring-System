"""Create N demo devices with licenses and save them to data/licenses.json."""
import _path  # noqa: F401
import argparse
import json

from swatah import config
from swatah.cloud import init_db, register_license

p = argparse.ArgumentParser()
p.add_argument("--count", type=int, default=12)
a = p.parse_args()

init_db()
licenses = {f"device_{i:02d}": register_license(config.DB_PATH, f"device_{i:02d}") for i in range(1, a.count + 1)}
config.LICENSES_JSON.parent.mkdir(parents=True, exist_ok=True)
config.LICENSES_JSON.write_text(json.dumps(licenses, indent=2))
print(f"Registered {len(licenses)} devices -> {config.LICENSES_JSON}")
