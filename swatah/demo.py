"""Seeds believable sample data so a freshly started (or restarted) demo deployment never shows an empty dashboard.

Demo licenses are fixed (LIC-DEMO-01 ... LIC-DEMO-12 for device_01 ... device_12) so you can point the edge
runner at the deployed URL. Reporting usage still requires the secret API key, so these keys alone are harmless.
"""
import random
from datetime import datetime, timedelta, timezone

from .cloud import _connect, register_license


def seed_demo_data(db_path, devices=12, days=90, seed=42):
    """Seed only if there is no usage yet. Returns True if data was added."""
    conn = _connect(db_path)
    try:
        if conn.execute("SELECT COUNT(*) FROM usage_events").fetchone()[0] > 0:
            return False
    finally:
        conn.close()

    rng = random.Random(seed)
    now = datetime.now(timezone.utc)
    rows = []
    for i in range(1, devices + 1):
        device_id = f"device_{i:02d}"
        key = register_license(db_path, device_id, key=f"LIC-DEMO-{i:02d}")
        base = rng.randint(20, 120)
        for d in range(days):
            if rng.random() < 0.15:  # some idle days
                continue
            ts = now - timedelta(days=d, hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
            rows.append((device_id, key, max(1, int(base * rng.uniform(0.5, 1.5))), ts.isoformat()))

    conn = _connect(db_path)
    conn.executemany("INSERT INTO usage_events (device_id, license_key, inferences, ts) VALUES (?,?,?,?)", rows)
    conn.commit()
    conn.close()
    return True
