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
import threading
import time
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Dict, List

from shadow_core.config import BASE_DIR
from shadow_core.database import log_activity

SECRETS_FILE = BASE_DIR / ".streamlit" / "secrets.toml"
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_LOCAL_RX_LOCK = threading.Lock()
_LOCAL_RX_THREAD: threading.Thread | None = None
_LOCAL_RX_MESSAGES: List[Dict[str, str]] = []


def validate_email_address(email: str) -> bool:
    return bool(_EMAIL_RE.fullmatch(str(email or "").strip()))


def is_email_password_placeholder(pw: str) -> bool:
    s = str(pw or "").strip().lower()
    return s in ("", "your-app-password", "your_app_password", "changeme")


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
    clean_pw = password.replace(" ", "").strip() if "gmail" in host.lower() else password.strip()
    content = (
        "[email]\n"
        f'smtp_host      = "{host.strip()}"\n'
        f"smtp_port      = {int(port)}\n"
        f'smtp_username  = "{user.strip()}"\n'
        f'smtp_password  = "{clean_pw}"\n'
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


def get_local_received_emails() -> List[Dict[str, str]]:
    with _LOCAL_RX_LOCK:
        return list(_LOCAL_RX_MESSAGES)


def ensure_local_receiver_running(host: str = "127.0.0.1", port: int = 1025) -> tuple[bool, str]:
    """Starts an in-process offline SMTP test receiver on 127.0.0.1:1025 if not already listening."""
    global _LOCAL_RX_THREAD
    if is_local_receiver_online(host, port):
        return True, f"Offline SMTP test receiver already listening on {host}:{port}."

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        srv.bind((host, port))
        srv.listen(8)
    except Exception as exc:
        return False, f"Unable to bind {host}:{port}: {exc}"

    def _serve_loop():
        while True:
            try:
                conn, _ = srv.accept()
                conn.settimeout(5)
                conn.sendall(b"220 localhost SHADOW-SMTP-Test-Receiver Ready\r\n")
                buf = b""
                in_data = False
                while True:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                    while buf:
                        if in_data:
                            if b"\r\n.\r\n" in buf:
                                raw_mail, buf = buf.split(b"\r\n.\r\n", 1)
                                text_mail = raw_mail.decode("utf-8", errors="replace")
                                with _LOCAL_RX_LOCK:
                                    _LOCAL_RX_MESSAGES.insert(0, {
                                        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                        "raw": text_mail[:1500],
                                    })
                                    if len(_LOCAL_RX_MESSAGES) > 15:
                                        _LOCAL_RX_MESSAGES.pop()
                                in_data = False
                                conn.sendall(b"250 2.0.0 OK message captured by SHADOW local receiver\r\n")
                            else:
                                break
                        elif b"\r\n" in buf:
                            line, buf = buf.split(b"\r\n", 1)
                            cmd = line.decode("utf-8", errors="replace").upper().strip()
                            if cmd.startswith(("HELO", "EHLO")):
                                conn.sendall(b"250-localhost\r\n250-8BITMIME\r\n250 OK\r\n")
                            elif cmd.startswith(("MAIL ", "RCPT ")):
                                conn.sendall(b"250 OK\r\n")
                            elif cmd.startswith("DATA"):
                                in_data = True
                                conn.sendall(b"354 Start mail input; end with <CRLF>.<CRLF>\r\n")
                            elif cmd.startswith("QUIT"):
                                conn.sendall(b"221 Bye\r\n")
                                conn.close()
                                break
                            else:
                                conn.sendall(b"250 OK\r\n")
                        else:
                            break
                    if not in_data and cmd.startswith("QUIT"):
                        break
            except Exception:
                continue

    _LOCAL_RX_THREAD = threading.Thread(target=_serve_loop, daemon=True)
    _LOCAL_RX_THREAD.start()
    return True, f"Offline SMTP test receiver started on {host}:{port}."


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
    host_lower = str(smtp_host).strip().lower()
    port_num = int(smtp_port)
    clean_pass = str(smtp_pass or "").replace(" ", "").strip() if "gmail" in host_lower else str(smtp_pass or "").strip()

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender or smtp_user or "shadow@campus.local"
    msg["To"] = recipient_clean
    msg.set_content(body)

    try:
        if host_lower in ("localhost", "127.0.0.1") or port_num == 1025:
            with smtplib.SMTP(smtp_host, port_num, timeout=10) as srv:
                srv.send_message(msg)
            lat = round((time.time() - t0) * 1000.0, 1)
            log_activity(actor, "EMAIL_LOCAL_SENT", recipient_clean, f"Subject={subject} ({lat} ms)")
            return {"ok": True, "mode": "Localhost Receiver (1025)", "latency_ms": lat, "recipient": recipient_clean}

        if is_email_password_placeholder(clean_pass) and "gmail" in host_lower:
            err_msg = (
                "Gmail 16-char App Password is not set (placeholder detected in .streamlit/secrets.toml). "
                "Open 'Configure Gmail / SMTP Credentials' above, paste your Google App Password, or click "
                "'Start Offline Test Receiver (1025)' for instant local verification."
            )
            log_activity(actor, "EMAIL_FAILED", recipient_clean, err_msg, level="WARNING")
            return {"ok": False, "error": err_msg, "recipient": recipient_clean}

        ctx = ssl.create_default_context()
        used_mode = f"{smtp_host}:{port_num}"
        if port_num == 465:
            with smtplib.SMTP_SSL(smtp_host, port_num, context=ctx, timeout=20) as srv:
                if smtp_user and clean_pass:
                    srv.login(smtp_user, clean_pass)
                srv.send_message(msg)
        else:
            try:
                with smtplib.SMTP(smtp_host, port_num, timeout=15) as srv:
                    srv.ehlo()
                    if srv.has_extn("STARTTLS"):
                        srv.starttls(context=ctx)
                        srv.ehlo()
                    if smtp_user and clean_pass:
                        srv.login(smtp_user, clean_pass)
                    srv.send_message(msg)
            except (smtplib.SMTPServerDisconnected, TimeoutError, OSError):
                if "gmail" in host_lower:
                    used_mode = f"{smtp_host}:465 (SSL fallback)"
                    with smtplib.SMTP_SSL(smtp_host, 465, context=ctx, timeout=20) as srv:
                        if smtp_user and clean_pass:
                            srv.login(smtp_user, clean_pass)
                        srv.send_message(msg)
                else:
                    raise

        lat = round((time.time() - t0) * 1000.0, 1)
        log_activity(actor, "EMAIL_SMTP_SENT", recipient_clean, f"Host={used_mode} ({lat} ms)")
        return {"ok": True, "mode": used_mode, "latency_ms": lat, "recipient": recipient_clean}
    except Exception as exc:
        log_activity(actor, "EMAIL_FAILED", recipient_clean, str(exc), level="WARNING")
        return {"ok": False, "error": str(exc), "recipient": recipient_clean}
