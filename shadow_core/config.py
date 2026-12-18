"""
SHADOW - Configuration & Cryptographic Security Utilities
Loads environment variables from .env without ever exposing secrets to the UI or Git.
"""

import os
import hashlib
import hmac
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"
if ENV_FILE.exists():
    load_dotenv(dotenv_path=ENV_FILE, override=False)
else:
    load_dotenv(override=False)

ASSETS_DIR = BASE_DIR / "assets"
MODELS_DIR = BASE_DIR / "models"
MODELS_DIR.mkdir(parents=True, exist_ok=True)
BACKUPS_DIR = BASE_DIR / "backups"
BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR = BASE_DIR / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = BASE_DIR / os.getenv("SHADOW_DB_PATH", "shadow_campus.db")
DATABASE_URL = f"sqlite:///{DB_PATH.as_posix()}"

YOLO_WEIGHTS_PATH = BASE_DIR / os.getenv("SHADOW_YOLO_WEIGHTS", "models/yolov8n.pt")
DEFAULT_CONFIDENCE = float(os.getenv("SHADOW_CONFIDENCE_THRESHOLD", "0.40"))
PROCESS_INTERVAL_SEC = float(os.getenv("SHADOW_PROCESS_INTERVAL_SEC", "1.0"))

BOOTSTRAP_CRED_FILE = BASE_DIR / ".shadow_init_admin.txt"


def hash_password(password: str, salt: str | None = None) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a cryptographic random salt."""
    if not salt:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 150_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against PBKDF2-HMAC-SHA256 or legacy SHA-256 hash."""
    if not stored_hash:
        return False
    if stored_hash.startswith("pbkdf2_sha256$"):
        parts = stored_hash.split("$")
        if len(parts) != 3:
            return False
        _, salt, expected_hex = parts
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 150_000)
        return hmac.compare_digest(dk.hex(), expected_hex)
    # Legacy SHA-256 compatibility check
    legacy = hashlib.sha256(password.encode("utf-8")).hexdigest()
    return hmac.compare_digest(legacy, stored_hash)


def get_or_create_initial_admin_password() -> tuple[str, bool]:
    """
    Returns (password, generated_now).
    Reads SHADOW_ADMIN_PASSWORD from environment if set; otherwise generates a random
    initial setup credential and stores it in .shadow_init_admin.txt (never committed).
    """
    env_pw = os.getenv("SHADOW_ADMIN_PASSWORD", "").strip()
    if env_pw:
        return env_pw, False
    if BOOTSTRAP_CRED_FILE.exists():
        content = BOOTSTRAP_CRED_FILE.read_text(encoding="utf-8")
        for line in content.splitlines():
            if line.startswith("INITIAL_ADMIN_PASSWORD="):
                val = line.split("=", 1)[1].strip()
                if val:
                    return val, False
    generated = f"Shadow-{secrets.token_urlsafe(9)}"
    BOOTSTRAP_CRED_FILE.write_text(
        "# SHADOW First-Run Administrator Bootstrap Credentials (Local Only - Ignored by Git)\n"
        f"INITIAL_ADMIN_USERNAME={os.getenv('SHADOW_ADMIN_USERNAME', 'admin')}\n"
        f"INITIAL_ADMIN_PASSWORD={generated}\n",
        encoding="utf-8",
    )
    return generated, True
