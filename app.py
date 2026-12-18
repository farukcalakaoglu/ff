from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import re
import sqlite3
import uuid
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_from_directory

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = BASE_DIR / "static" / "uploads"
DB_PATH = DATA_DIR / "cosmic_vision.db"

DATA_DIR.mkdir(exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 300 * 1024 * 1024


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def initialize_database():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS archive (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                data TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()


def store_media_data_urls(value):
    """Store embedded image/video data URLs as files and return stable URLs."""
    if isinstance(value, dict):
        return {key: store_media_data_urls(item) for key, item in value.items()}
    if isinstance(value, list):
        return [store_media_data_urls(item) for item in value]
    if not isinstance(value, str) or not value.startswith(("data:image/", "data:video/")):
        return value

    match = re.match(r"^data:((?:image|video)/[a-zA-Z0-9.+-]+);base64,(.+)$", value, re.DOTALL)
    if not match:
        raise ValueError("Görsel verisi geçersiz.")
    mime_type, encoded = match.groups()
    try:
        raw = base64.b64decode(encoded, validate=True)
    except Exception as exc:
        raise ValueError("Görsel base64 verisi okunamadı.") from exc

    limit = 45 * 1024 * 1024 if mime_type.startswith("video/") else 2 * 1024 * 1024
    if len(raw) > limit:
        raise ValueError("Video dosyası en fazla 45 MB, görsel dosyası en fazla 2 MB olabilir.")

    extension = mimetypes.guess_extension(mime_type) or ".img"
    if extension == ".jpe":
        extension = ".jpg"
    digest = hashlib.sha256(raw).hexdigest()
    filename = f"{digest}{extension}"
    destination = UPLOAD_DIR / filename
    if not destination.exists():
        destination.write_bytes(raw)
    return f"/static/uploads/{filename}"


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/archive")
def get_archive():
    with get_connection() as conn:
        row = conn.execute("SELECT data FROM archive WHERE id = 1").fetchone()
    if row is None:
        return jsonify({"data": None})
    return jsonify({"data": json.loads(row["data"])})


@app.put("/api/archive")
def save_archive():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Geçerli bir JSON arşiv verisi gönderilmedi."}), 400

    required = ("shows", "seasons", "episodes", "characters", "prompts", "covers", "future")
    if any(not isinstance(payload.get(key), list) for key in required):
        return jsonify({"error": "Arşiv koleksiyonlarının tamamı liste olmalıdır."}), 400

    try:
        stored_payload = store_media_data_urls(payload)
        serialized = json.dumps(stored_payload, ensure_ascii=False)
        with get_connection() as conn:
            conn.execute("""
                INSERT INTO archive (id, data, updated_at)
                VALUES (1, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(id) DO UPDATE SET
                    data = excluded.data,
                    updated_at = CURRENT_TIMESTAMP
            """, (serialized,))
            conn.commit()
    except (ValueError, OSError) as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({"ok": True, "message": "Arşiv SQLite veritabanına kaydedildi."})


@app.get("/api/health")
def health():
    return jsonify({"ok": True, "database": str(DB_PATH.name)})


@app.errorhandler(413)
def too_large(_error):
    return jsonify({"error": "Gönderilen veri çok büyük."}), 413


initialize_database()

import socket

def find_free_port(start_port=5000):
    port = start_port

    while True:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
        port += 1
if __name__ == "__main__":
    port = find_free_port()

    print(f"Uygulama portu: {port}")
    print(f"Bilgisayar: http://127.0.0.1:{port}")
    print(f"Telefon: http://192.168.2.35:{port}")

    app.run(host="0.0.0.0", port=port, debug=False)