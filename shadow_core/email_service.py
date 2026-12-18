"""
SHADOW - Real Email Notification Service (Option 2 alongside Mobile SMS)
Supports:
1. Live Google Gmail SMTP (smtp.gmail.com:587 STARTTLS / 465 SSL) via .streamlit/secrets.toml or .env
2. Zero-credential Offline Localhost Receiver (127.0.0.1:1025) for local_email_receiver.py
Never commits passwords or secrets.toml to GitHub.
"""

from __future__ import annotations

import os
import re
import smtplib
import socket
import ssl
import time
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Dict

from shadow_core.config import BASE_DIR
from shadow_core.database import log_activity

SECRETS_FILE = BASE_DIR / ".streamlit" / "secrets.toml"
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def validate_email_address(email: str) -> bool:
    return bool(_EMAIL_RE.fullmatch(str(email or "").strip()))


def load_email_config() -> Dict[str, Any]:
    """Loads SMTP settings from .streamlit/secrets.toml or environment variables without raising."""
    cfg: Dict[str, Any] = {
        "smtp_host": os.getenv("SHADOW_SMTP_HOST", "smtp.gmail.com"),
        "smtp_port": int(os.getenv("SHADOW_SMTP_PORT", "587")),
        "smtp_username": os.getenv("SHADOW_SMTP_USER", ""),
        "smtp_password": os.getenv("SHADOW_SMTP_PASS", ""),
        "sender_email": os.getenv("SHADOW_SMTP_SENDER", ""),
        "test_recipient": os.getenv("SHADOW_SMTP_RECIPIENT", ""),
    }
    if SECRETS_FILE.exists():
        try:
            import tomllib
            parsed = tomllib.loads(SECRETS_FILE.read_text(encoding="utf-8"))
            em = parsed.get("email", {})
            for k in ("smtp_host", "smtp_port", "smtp_username", "smtp_password", "sender_email", "test_recipient"):
                if k in em and em[k] not in (None, ""):
                    cfg[k] = em[k]
        except Exception:
            pass
    if not cfg["sender_email"]:
        cfg["sender_email"] = cfg["smtp_username"]
    if not cfg["test_recipient"]:
        cfg["test_recipient"] = cfg["smtp_username"]
    return cfg


def save_email_config(host: str, port: int, user: str, password: str, sender: str, recipient: str) -> None:
    SECRETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    content = (
        "[email]\n"
        f'smtp_host      = "{host.strip()}"\n'
        f"smtp_port      = {int(port)}\n"
        f'smtp_username  = "{user.strip()}"\n'
        f'smtp_password  = "{password.strip()}"\n'
        f'sender_email   = "{sender.strip()}"\n'
        f'test_recipient = "{recipient.strip()}"\n'
    )
    SECRETS_FILE.write_text(content, encoding="utf-8")


def is_local_receiver_online(host: str = "127.0.0.1", port: int = 1025) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.35):
            return True
    except Exception:
        return False


def send_real_email(
    smtp_host: str,
    smtp_port: int,
    smtp_user: str,
    smtp_pass: str,
    sender: str,
    recipient: str,
    subject: str,
    body: str,
    actor: str = "admin",
) -> Dict[str, Any]:
    """Dispatches a real RFC-822 email over localhost:1025 or TLS/SSL SMTP and returns verified status."""
    recipient_clean = str(recipient or "").strip()
    if not validate_email_address(recipient_clean):
        err_msg = f"Invalid recipient email address: '{recipient_clean}'. Enter a valid email (e.g. faculty@campus.edu)."
        log_activity(actor, "EMAIL_FAILED", recipient_clean or "empty", err_msg, level="WARNING")
        return {"ok": False, "error": err_msg, "recipient": recipient_clean}

    t0 = time.time()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender or smtp_user or "shadow@campus.local"
    msg["To"] = recipient_clean
    msg.set_content(body)

    host_lower = str(smtp_host).strip().lower()
    port_num = int(smtp_port)

    try:
        if host_lower in ("localhost", "127.0.0.1") or port_num == 1025:
            with smtplib.SMTP(smtp_host, port_num, timeout=10) as srv:
                srv.send_message(msg)
            lat = round((time.time() - t0) * 1000.0, 1)
            log_activity(actor, "EMAIL_LOCAL_SENT", recipient, f"Subject={subject} ({lat} ms)")
            return {"ok": True, "mode": "Localhost Receiver (1025)", "latency_ms": lat, "recipient": recipient}

        if str(smtp_pass).strip() in ("", "your-app-password") and "gmail" in host_lower:
            return {
                "ok": False,
                "error": (
                    "Gmail App Password is not configured in .streamlit/secrets.toml. "
                    "Generate a 16-character Google App Password or test offline using Localhost Receiver (Port 1025)."
                ),
            }

        ctx = ssl.create_default_context()
        if port_num == 465:
            with smtplib.SMTP_SSL(smtp_host, port_num, context=ctx, timeout=20) as srv:
                if smtp_user and smtp_pass:
                    srv.login(smtp_user, smtp_pass)
                srv.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, port_num, timeout=20) as srv:
                srv.ehlo()
                if srv.has_extn("STARTTLS"):
                    srv.starttls(context=ctx)
                    srv.ehlo()
                if smtp_user and smtp_pass:
                    srv.login(smtp_user, smtp_pass)
                srv.send_message(msg)

        lat = round((time.time() - t0) * 1000.0, 1)
        log_activity(actor, "EMAIL_SMTP_SENT", recipient, f"Host={smtp_host}:{port_num} ({lat} ms)")
        return {"ok": True, "mode": f"{smtp_host}:{port_num}", "latency_ms": lat, "recipient": recipient}
    except Exception as exc:
        log_activity(actor, "EMAIL_FAILED", recipient, str(exc), level="WARNING")
        return {"ok": False, "error": str(exc)}
