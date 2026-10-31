"""Cloud usage API + billing dashboard (Flask + SQLite).

Endpoints
  POST /license/validate   edge device checks its license before running a model
  POST /usage              edge device reports inference counts (license enforced)
  GET  /api/summary        JSON usage + estimated charges
  GET  /dashboard          HTML view of the same data
  GET  /health
"""
import hmac
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, g, jsonify, render_template, request

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS licenses (
    license_key TEXT PRIMARY KEY,
    device_id   TEXT NOT NULL UNIQUE,
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usage_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   TEXT NOT NULL,
    license_key TEXT NOT NULL,
    inferences  INTEGER NOT NULL CHECK (inferences > 0),
    ts          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_usage_device ON usage_events(device_id);
"""


def _connect(db_path):
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def init_db(db_path=None):
    conn = _connect(db_path or config.DB_PATH)
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()


def register_license(db_path, device_id, key=None):
    """Create (or fetch) the license for a device. Returns the license key."""
    conn = _connect(db_path)
    row = conn.execute("SELECT license_key FROM licenses WHERE device_id=?", (device_id,)).fetchone()
    if row:
        key = row["license_key"]
    else:
        key = key or "LIC-" + secrets.token_hex(8).upper()
        conn.execute("INSERT INTO licenses VALUES (?,?,1,?)",
                     (key, device_id, datetime.now(timezone.utc).isoformat()))
        conn.commit()
    conn.close()
    return key


def create_app(db_path=None, api_key=None, demo_mode=None):
    resolved_key = api_key or config.API_KEY
    if os.getenv("SWATAH_ENV") == "production" and resolved_key in ("", "dev-secret-key"):
        raise RuntimeError("Refusing to start in production with the default API key. Set SWATAH_API_KEY.")
    if demo_mode is None:
        demo_mode = os.getenv("SWATAH_DEMO_MODE", "0") == "1"

    app = Flask(__name__)
    app.config["DB_PATH"] = db_path or config.DB_PATH
    app.config["API_KEY"] = resolved_key
    app.config["DEMO_MODE"] = demo_mode
    init_db(app.config["DB_PATH"])
    if demo_mode:
        from .demo import seed_demo_data  # imported here to avoid a circular import
        seed_demo_data(app.config["DB_PATH"])

    def db():
        if "db" not in g:
            g.db = _connect(app.config["DB_PATH"])
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    def authorized():
        header = request.headers.get("Authorization", "")
        token = header[7:] if header.startswith("Bearer ") else ""
        return hmac.compare_digest(token, app.config["API_KEY"])

    def license_ok(device_id, license_key):
        row = db().execute(
            "SELECT active FROM licenses WHERE license_key=? AND device_id=?",
            (license_key, device_id)).fetchone()
        return bool(row and row["active"])

    @app.get("/health")
    def health():
        return jsonify({"status": "ok"})

    @app.post("/license/validate")
    def validate():
        if not authorized():
            return jsonify({"error": "unauthorized"}), 401
        d = request.get_json(silent=True) or {}
        valid = license_ok(d.get("device_id", ""), d.get("license_key", ""))
        return jsonify({"valid": valid}), (200 if valid else 403)

    @app.post("/usage")
    def usage():
        if not authorized():
            return jsonify({"error": "unauthorized"}), 401
        d = request.get_json(silent=True) or {}
        device_id, license_key, n = d.get("device_id"), d.get("license_key"), d.get("inferences")
        if not device_id or not license_key or not isinstance(n, int) or isinstance(n, bool) or n <= 0:
            return jsonify({"error": "device_id, license_key and positive integer inferences required"}), 400
        if not license_ok(device_id, license_key):
            return jsonify({"error": "invalid or inactive license"}), 403
        conn = db()
        conn.execute("INSERT INTO usage_events (device_id, license_key, inferences, ts) VALUES (?,?,?,?)",
                     (device_id, license_key, n, datetime.now(timezone.utc).isoformat()))
        conn.commit()
        return jsonify({"message": "Usage logged successfully!", "logged": n}), 200

    def summary():
        conn = db()
        devices = [dict(r) for r in conn.execute(
            "SELECT device_id, SUM(inferences) AS inferences, MAX(ts) AS last_updated "
            "FROM usage_events GROUP BY device_id ORDER BY device_id")]
        monthly = [dict(r) for r in conn.execute(
            "SELECT substr(ts,1,7) AS month, SUM(inferences) AS inferences "
            "FROM usage_events GROUP BY month ORDER BY month")]
        rate = config.PRICE_PER_1000
        for row in devices:
            row["charge"] = round(row["inferences"] / 1000 * rate, 4)
        for row in monthly:
            row["charge"] = round(row["inferences"] / 1000 * rate, 4)
        total = sum(r["inferences"] for r in devices)
        return {"total_inferences": total, "total_charge": round(total / 1000 * rate, 4),
                "price_per_1000": rate, "devices": devices, "monthly": monthly}

    @app.get("/api/summary")
    def api_summary():
        return jsonify(summary())

    @app.get("/dashboard")
    def dashboard():
        return render_template("dashboard.html", demo_mode=app.config["DEMO_MODE"], **summary())

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, threaded=True)
