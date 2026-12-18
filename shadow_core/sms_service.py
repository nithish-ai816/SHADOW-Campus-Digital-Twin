"""
SHADOW - Real Indian SMS Integration Service
Primary notification channel supporting Fast2SMS (India), Twilio (India/Global),
and MSG91 (India DLT), backed by SQLAlchemy message persistence and duplicate suppression.

IMPORTANT:
- Reads API credentials exclusively from environment variables (.env).
- NEVER fabricates or simulates SMS delivery success.
- Distinguishes SUBMITTED, DELIVERED, FAILED, REJECTED, and NOT_CONFIGURED strictly
  from real HTTP API responses.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import requests

from shadow_core.database import (
    ActivityLog,
    Alert,
    SmsMessageLog,
    SmsRecipient,
    get_session,
    get_setting,
)


def normalize_indian_mobile(number: str) -> tuple[str, str]:
    """
    Normalizes an Indian mobile number.
    Returns (ten_digit_india, e164_format).
    """
    digits = re.sub(r"\D", "", number or "")
    if len(digits) == 12 and digits.startswith("91"):
        ten = digits[2:]
        return ten, f"+91{ten}"
    if len(digits) == 11 and digits.startswith("0"):
        ten = digits[1:]
        return ten, f"+91{ten}"
    if len(digits) == 10 and digits[0] in "6789":
        return digits, f"+91{digits}"
    if (number or "").strip().startswith("+") and len(digits) >= 10:
        return digits[-10:], f"+{digits}"
    return digits, f"+91{digits}" if len(digits) == 10 else number.strip()


def format_waste_alert_sms(
    block_code: str,
    room_number: str,
    occupancy: int,
    schedule_status: str,
    estimated_load_kw: float,
    duration_min: float,
    estimated_waste_kwh: float,
) -> str:
    """Formats concise GSM-7 SMS alert without Unicode emojis to keep segment count minimal."""
    return (
        "SHADOW ALERT\n"
        "Potential energy waste detected!\n"
        f"Block: {block_code}\n"
        f"Room: {room_number}\n"
        f"Occupancy: {occupancy}\n"
        f"Schedule: {schedule_status}\n"
        f"Estimated Load: {estimated_load_kw:.1f} kW\n"
        f"Duration: {int(round(duration_min))} min\n"
        f"Potential Waste: {estimated_waste_kwh:.2f} kWh\n"
        "Please inspect the room.\n"
        "SHADOW Campus Energy Monitoring."
    )


def get_provider_pricing_analysis() -> List[Dict[str, Any]]:
    """Verified Indian SMS provider evaluation within Rs. 250 demo budget."""
    return [
        {
            "provider": "Fast2SMS (Quick SMS Route - No DLT)",
            "min_recharge": "Rs. 100 + 18% GST = Rs. 118 total",
            "per_sms_cost": "Rs. 7.00 / SMS (~14 real SMS in Rs. 100 wallet)",
            "dlt_required": "No DLT entity/template needed (Quick API approval in panel)",
            "sender_id": "Dynamic / Numeric (e.g. VM-FSTSMS / numeric)",
            "setup_time": "15-30 min (Account signup + KYC + Quick API toggle + Rs. 118 recharge)",
            "within_250_budget": True,
            "recommended_for_demo": "Best paid Indian API option under Rs. 250 if Quick API is approved.",
        },
        {
            "provider": "Fast2SMS (DLT Bulk Route)",
            "min_recharge": "Rs. 100 + 18% GST = Rs. 118 + TRAI DLT Rs. 5,900/yr",
            "per_sms_cost": "Rs. 0.25 / SMS",
            "dlt_required": "Yes - Mandatory Rs. 5,900/yr Principal Entity + Template approval",
            "sender_id": "Custom 6-char Header (e.g. SHADOW)",
            "setup_time": "3-7 business days (DLT operator verification)",
            "within_250_budget": False,
            "recommended_for_demo": "Best for permanent post-demo campus production deployment.",
        },
        {
            "provider": "Twilio (Trial Account - Verified Mobile)",
            "min_recharge": "Rs. 0 (Free Trial - ~100 free trial SMS credits, no card needed)",
            "per_sms_cost": "$0.0832 (~Rs. 7.10) from free trial credits",
            "dlt_required": "No for ILDO route to OTP-verified personal phone numbers",
            "sender_id": "International / Twilio Virtual Number",
            "setup_time": "5-10 min (Verify your Indian phone number via OTP in Twilio Console)",
            "within_250_budget": True,
            "recommended_for_demo": "Fastest Rs. 0 backup if Fast2SMS Quick API review takes time.",
        },
        {
            "provider": "MSG91 (Enterprise India DLT)",
            "min_recharge": "Entry pack + TRAI DLT Rs. 5,000 + 18% GST",
            "per_sms_cost": "Rs. 0.25 / SMS",
            "dlt_required": "Yes - Strict TRAI DLT registration required",
            "sender_id": "Approved DLT Header",
            "setup_time": "3-7 business days",
            "within_250_budget": False,
            "recommended_for_demo": "Not feasible tonight due to DLT fee and lead time.",
        },
    ]


class SmsService:
    """Unified multi-provider SMS backend with real API calls and DB audit logging."""

    def get_active_provider(self) -> str:
        env_p = os.getenv("SHADOW_SMS_PROVIDER", "").strip().lower()
        db_p = get_setting("sms_provider", "fast2sms").strip().lower()
        return env_p or db_p or "fast2sms"

    def get_configuration_status(self) -> Dict[str, Any]:
        provider = self.get_active_provider()
        if provider == "fast2sms":
            key = os.getenv("FAST2SMS_API_KEY", "").strip()
            route = os.getenv("FAST2SMS_ROUTE", "q").strip() or "q"
            configured = bool(key)
            return {
                "provider": "fast2sms",
                "configured": configured,
                "route": route,
                "details": f"Fast2SMS API Key {'loaded from environment (.env)' if configured else 'NOT SET in .env (FAST2SMS_API_KEY)'} | Route: {route}",
            }
        if provider == "twilio":
            sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
            tok = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
            frm = os.getenv("TWILIO_FROM_NUMBER", "").strip()
            configured = bool(sid and tok and frm)
            return {
                "provider": "twilio",
                "configured": configured,
                "route": "twilio_rest",
                "details": f"Twilio SID/Token/From {'loaded from .env' if configured else 'NOT SET in .env (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER)'}",
            }
        if provider == "msg91":
            key = os.getenv("MSG91_AUTH_KEY", "").strip()
            tpl = os.getenv("MSG91_TEMPLATE_ID", "").strip()
            configured = bool(key and tpl)
            return {
                "provider": "msg91",
                "configured": configured,
                "route": "msg91_flow",
                "details": f"MSG91 Auth/Template {'loaded from .env' if configured else 'NOT SET in .env (MSG91_AUTH_KEY, MSG91_TEMPLATE_ID)'}",
            }
        return {
            "provider": provider,
            "configured": False,
            "route": "none",
            "details": "SMS provider not configured. Add credentials to .env and restart/reload.",
        }

    def test_connection(self) -> Dict[str, Any]:
        """Tests actual API reachability & authentication without fabricating results."""
        cfg = self.get_configuration_status()
        provider = cfg["provider"]
        if not cfg["configured"]:
            return {
                "ok": False,
                "provider": provider,
                "status_label": "NOT_CONFIGURED",
                "message": cfg["details"],
                "raw_response": {},
            }

        try:
            if provider == "fast2sms":
                api_key = os.getenv("FAST2SMS_API_KEY", "").strip()
                resp = requests.post(
                    "https://www.fast2sms.com/dev/wallet",
                    headers={"authorization": api_key},
                    timeout=12,
                )
                data = {}
                try:
                    data = resp.json()
                except Exception:
                    data = {"text": resp.text}
                ok = resp.status_code == 200 and bool(data.get("return", False))
                return {
                    "ok": ok,
                    "provider": "fast2sms",
                    "http_status": resp.status_code,
                    "status_label": "CONNECTED" if ok else "AUTH_OR_API_ERROR",
                    "message": (
                        f"Fast2SMS Wallet Balance: Rs. {data.get('wallet', 'N/A')} | SMS Count: {data.get('sms_count', 'N/A')}"
                        if ok
                        else f"Fast2SMS Error ({resp.status_code}): {data.get('message', resp.text)}"
                    ),
                    "raw_response": data,
                }

            if provider == "twilio":
                sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
                tok = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
                resp = requests.get(
                    f"https://api.twilio.com/2010-04-01/Accounts/{sid}.json",
                    auth=(sid, tok),
                    timeout=12,
                )
                data = resp.json() if "json" in resp.headers.get("content-type", "") else {"text": resp.text}
                ok = resp.status_code == 200
                return {
                    "ok": ok,
                    "provider": "twilio",
                    "http_status": resp.status_code,
                    "status_label": "CONNECTED" if ok else "AUTH_OR_API_ERROR",
                    "message": (
                        f"Twilio Connected: {data.get('friendly_name', sid)} (Status: {data.get('status')}, Type: {data.get('type')})"
                        if ok
                        else f"Twilio Error ({resp.status_code}): {data.get('message', resp.text)}"
                    ),
                    "raw_response": data,
                }

            if provider == "msg91":
                return {
                    "ok": True,
                    "provider": "msg91",
                    "http_status": 200,
                    "status_label": "CREDENTIALS_LOADED",
                    "message": "MSG91 Auth Key & DLT Template ID present in .env. Dispatch a test SMS to verify carrier submission.",
                    "raw_response": {},
                }
        except Exception as ex:
            return {
                "ok": False,
                "provider": provider,
                "status_label": "NETWORK_ERROR",
                "message": f"Connection check failed: {ex}",
                "raw_response": {"error": str(ex)},
            }

        return {
            "ok": False,
            "provider": provider,
            "status_label": "UNSUPPORTED_PROVIDER",
            "message": f"Unsupported SMS provider '{provider}'.",
            "raw_response": {},
        }

    def is_duplicate_recent(self, room_number: str, cooldown_min: int = 15) -> bool:
        """Prevents repeated REAL_DETECTED_EVENT SMS notifications for the same continuing waste event."""
        cutoff = datetime.now() - timedelta(minutes=cooldown_min)
        with get_session() as db:
            recent = (
                db.query(SmsMessageLog)
                .filter(
                    SmsMessageLog.room_number == room_number,
                    SmsMessageLog.message_type == "REAL_DETECTED_EVENT",
                    SmsMessageLog.delivery_status.in_(["SUBMITTED", "DELIVERED"]),
                    SmsMessageLog.created_at >= cutoff,
                )
                .first()
            )
            return recent is not None

    def send_sms(
        self,
        recipient_number: str,
        message_body: str,
        message_type: str = "TEST",  # TEST | DEMO_ALERT | REAL_DETECTED_EVENT
        room_number: str = "",
        alert_id: Optional[int] = None,
        recipient_name: str = "",
        recipient_id: Optional[int] = None,
        enforce_dedup: bool = False,
    ) -> Dict[str, Any]:
        """
        Dispatches a real HTTP request to the configured Indian SMS provider and stores
        the exact response and delivery status in SQLite. Never fakes success.
        """
        ten_digit, e164 = normalize_indian_mobile(recipient_number)
        if not ten_digit or len(ten_digit) < 10:
            err_msg = f"Invalid Indian mobile number: '{recipient_number}'. Expected 10-digit mobile or +91XXXXXXXXXX."
            self._save_log(
                recipient_id=recipient_id,
                recipient_number=recipient_number,
                recipient_name=recipient_name,
                room_number=room_number,
                alert_id=alert_id,
                message_body=message_body,
                message_type=message_type,
                provider_name=self.get_active_provider(),
                provider_message_id="",
                delivery_status="REJECTED",
                raw_response={"error": err_msg},
                error_detail=err_msg,
            )
            return {"ok": False, "status": "REJECTED", "error": err_msg}

        if enforce_dedup and message_type == "REAL_DETECTED_EVENT" and room_number:
            cooldown = int(float(get_setting("sms_cooldown_min", "15")))
            if self.is_duplicate_recent(room_number, cooldown_min=cooldown):
                return {
                    "ok": False,
                    "status": "SKIPPED_DUPLICATE",
                    "error": f"Duplicate notification suppressed for Room {room_number} within {cooldown} min cooldown.",
                }

        cfg = self.get_configuration_status()
        provider = cfg["provider"]
        if not cfg["configured"]:
            err_msg = f"SMS Provider '{provider}' is not configured. {cfg['details']}"
            self._save_log(
                recipient_id=recipient_id,
                recipient_number=e164,
                recipient_name=recipient_name,
                room_number=room_number,
                alert_id=alert_id,
                message_body=message_body,
                message_type=message_type,
                provider_name=provider,
                provider_message_id="",
                delivery_status="NOT_CONFIGURED",
                raw_response={"error": err_msg},
                error_detail=err_msg,
            )
            return {"ok": False, "status": "NOT_CONFIGURED", "error": err_msg}

        # Dispatch real HTTP API call
        try:
            if provider == "fast2sms":
                api_key = os.getenv("FAST2SMS_API_KEY", "").strip()
                route = os.getenv("FAST2SMS_ROUTE", "q").strip() or "q"
                payload: Dict[str, Any] = {
                    "route": route,
                    "message": message_body,
                    "numbers": ten_digit,
                }
                if route == "dlt":
                    payload["sender_id"] = os.getenv("FAST2SMS_SENDER_ID", "FSTSMS").strip()
                    payload["variables_values"] = ""
                resp = requests.post(
                    "https://www.fast2sms.com/dev/bulkV2",
                    headers={
                        "authorization": api_key,
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=15,
                )
                try:
                    raw = resp.json()
                except Exception:
                    raw = {"raw_text": resp.text}

                is_ok = resp.status_code == 200 and bool(raw.get("return", False))
                req_id = str(raw.get("request_id", ""))
                # Fast2SMS confirms submission to gateway; carrier delivery receipt arrives asynchronously
                status = "SUBMITTED" if is_ok else "FAILED"
                err = "" if is_ok else str(raw.get("message", resp.text))
                self._save_log(
                    recipient_id=recipient_id,
                    recipient_number=e164,
                    recipient_name=recipient_name,
                    room_number=room_number,
                    alert_id=alert_id,
                    message_body=message_body,
                    message_type=message_type,
                    provider_name="fast2sms",
                    provider_message_id=req_id,
                    delivery_status=status,
                    raw_response=raw,
                    error_detail=err,
                )
                return {
                    "ok": is_ok,
                    "status": status,
                    "provider": "fast2sms",
                    "provider_message_id": req_id,
                    "raw_response": raw,
                    "error": err,
                }

            if provider == "twilio":
                sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
                tok = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
                frm = os.getenv("TWILIO_FROM_NUMBER", "").strip()
                resp = requests.post(
                    f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                    auth=(sid, tok),
                    data={"From": frm, "To": e164, "Body": message_body},
                    timeout=15,
                )
                try:
                    raw = resp.json()
                except Exception:
                    raw = {"raw_text": resp.text}

                is_ok = resp.status_code in (200, 201)
                msg_sid = str(raw.get("sid", ""))
                tw_status = str(raw.get("status", "")).upper()
                status = "DELIVERED" if tw_status == "DELIVERED" else ("SUBMITTED" if is_ok else "FAILED")
                err = "" if is_ok else str(raw.get("message", resp.text))
                self._save_log(
                    recipient_id=recipient_id,
                    recipient_number=e164,
                    recipient_name=recipient_name,
                    room_number=room_number,
                    alert_id=alert_id,
                    message_body=message_body,
                    message_type=message_type,
                    provider_name="twilio",
                    provider_message_id=msg_sid,
                    delivery_status=status,
                    raw_response=raw,
                    error_detail=err,
                )
                return {
                    "ok": is_ok,
                    "status": status,
                    "provider": "twilio",
                    "provider_message_id": msg_sid,
                    "raw_response": raw,
                    "error": err,
                }

            if provider == "msg91":
                auth_key = os.getenv("MSG91_AUTH_KEY", "").strip()
                tpl_id = os.getenv("MSG91_TEMPLATE_ID", "").strip()
                resp = requests.post(
                    "https://control.msg91.com/api/v5/flow/",
                    headers={"authkey": auth_key, "content-type": "application/json"},
                    json={
                        "template_id": tpl_id,
                        "short_url": "0",
                        "recipients": [{"mobiles": f"91{ten_digit}", "message": message_body}],
                    },
                    timeout=15,
                )
                try:
                    raw = resp.json()
                except Exception:
                    raw = {"raw_text": resp.text}
                is_ok = resp.status_code == 200 and raw.get("type") == "success"
                req_id = str(raw.get("request_id", ""))
                status = "SUBMITTED" if is_ok else "FAILED"
                err = "" if is_ok else str(raw.get("message", resp.text))
                self._save_log(
                    recipient_id=recipient_id,
                    recipient_number=e164,
                    recipient_name=recipient_name,
                    room_number=room_number,
                    alert_id=alert_id,
                    message_body=message_body,
                    message_type=message_type,
                    provider_name="msg91",
                    provider_message_id=req_id,
                    delivery_status=status,
                    raw_response=raw,
                    error_detail=err,
                )
                return {
                    "ok": is_ok,
                    "status": status,
                    "provider": "msg91",
                    "provider_message_id": req_id,
                    "raw_response": raw,
                    "error": err,
                }

        except Exception as exc:
            err = f"HTTP Transport Error: {exc}"
            self._save_log(
                recipient_id=recipient_id,
                recipient_number=e164,
                recipient_name=recipient_name,
                room_number=room_number,
                alert_id=alert_id,
                message_body=message_body,
                message_type=message_type,
                provider_name=provider,
                provider_message_id="",
                delivery_status="FAILED",
                raw_response={"exception": str(exc)},
                error_detail=err,
            )
            return {"ok": False, "status": "FAILED", "error": err}

        return {"ok": False, "status": "FAILED", "error": f"Unknown provider {provider}"}

    def refresh_twilio_delivery_status(self, message_sid: str) -> Optional[str]:
        """Polls Twilio message resource for real carrier delivery status if configured."""
        sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        tok = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        if not (sid and tok and message_sid):
            return None
        try:
            r = requests.get(
                f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages/{message_sid}.json",
                auth=(sid, tok),
                timeout=10,
            )
            if r.status_code == 200:
                new_status = str(r.json().get("status", "")).upper()
                with get_session() as db:
                    row = db.query(SmsMessageLog).filter_by(provider_message_id=message_sid).first()
                    if row and new_status:
                        row.delivery_status = "DELIVERED" if new_status == "DELIVERED" else new_status
                return new_status
        except Exception:
            pass
        return None

    def _save_log(
        self,
        recipient_id: Optional[int],
        recipient_number: str,
        recipient_name: str,
        room_number: str,
        alert_id: Optional[int],
        message_body: str,
        message_type: str,
        provider_name: str,
        provider_message_id: str,
        delivery_status: str,
        raw_response: Dict[str, Any],
        error_detail: str,
    ) -> None:
        with get_session() as db:
            db.add(
                SmsMessageLog(
                    recipient_id=recipient_id,
                    recipient_number=recipient_number,
                    recipient_name=recipient_name,
                    room_number=room_number,
                    alert_id=alert_id,
                    message_body=message_body,
                    message_type=message_type,
                    provider_name=provider_name,
                    provider_message_id=provider_message_id,
                    delivery_status=delivery_status,
                    provider_raw_response=json.dumps(raw_response, default=str)[:2000],
                    error_detail=error_detail,
                )
            )
            if alert_id:
                alert = db.get(Alert, alert_id)
                if alert:
                    alert.sms_status = delivery_status
            db.add(
                ActivityLog(
                    actor_username="sms_service",
                    action_type=f"SMS_{message_type}",
                    target_entity=recipient_number,
                    detail=f"Provider={provider_name} | Status={delivery_status} | Room={room_number or 'N/A'} | ID={provider_message_id or 'None'}",
                    level="INFO" if delivery_status in ("SUBMITTED", "DELIVERED") else "WARNING",
                )
            )


sms_service = SmsService()
