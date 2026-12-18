"""
SHADOW - Authorized Dry-Run Shutdown Workflow Service
Integrates ExternalDeviceManager (HMAC-SHA256 + safety circuit locks) with
SQLite persistent ShutdownRequest records.

IMPORTANT:
- Camera detection ALONE never triggers physical shutdown.
- Operates strictly in DRY-RUN SIMULATION MODE for campus safety unless connected
  to professionally installed and electrically certified switchgear.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from device_integration import ExternalDeviceManager, WorkflowState
from shadow_core.database import ActivityLog, Room, ShutdownRequest, get_session


class ShutdownService:
    def __init__(self):
        self.device_mgr = ExternalDeviceManager()

    def initiate_request(
        self,
        room_number: str,
        initiator: str = "admin",
        countdown_seconds: int = 60,
        alert_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Creates an authorized shutdown request requiring safety verification and countdown."""
        with get_session() as db:
            room = db.query(Room).filter_by(room_number=room_number).first()
            if not room:
                return {"ok": False, "error": f"Room {room_number} not found."}

            # Safety interlock: NEVER allow shutdown if occupancy is UNKNOWN or OCCUPIED
            if room.occupancy_status == "UNKNOWN":
                return {
                    "ok": False,
                    "error": f"SAFETY BLOCKED: Camera unavailable (Occupancy UNKNOWN) for Room {room_number}. Cannot initiate shutdown.",
                }
            if room.occupancy_status == "OCCUPIED" or room.last_people_count > 0:
                return {
                    "ok": False,
                    "error": f"SAFETY BLOCKED: Room {room_number} has {room.last_people_count} occupant(s). Shutdown prohibited.",
                }

            req_code = f"SHD-{room_number}-{uuid.uuid4().hex[:6].upper()}"
            req = ShutdownRequest(
                request_code=req_code,
                room_id=room.id,
                room_number=room_number,
                alert_id=alert_id,
                workflow_state=WorkflowState.COUNTDOWN_ACTIVE.value,
                safety_check_passed=True,
                countdown_seconds=countdown_seconds,
                initiator=initiator,
                status="COUNTDOWN",
                is_dry_run=True,
            )
            db.add(req)
            db.add(
                ActivityLog(
                    actor_username=initiator,
                    action_type="SHUTDOWN_INITIATED_DRY_RUN",
                    target_entity=f"Room {room_number}",
                    detail=f"Dry-run shutdown request {req_code} armed with {countdown_seconds}s safety countdown.",
                    level="WARNING",
                )
            )
            db.flush()
            return {"ok": True, "request_code": req_code, "request_id": req.id, "countdown_seconds": countdown_seconds}

    def cancel_request(self, request_id: int, actor: str = "admin", reason: str = "Manual operator override") -> Dict[str, Any]:
        with get_session() as db:
            req = db.get(ShutdownRequest, request_id)
            if not req:
                return {"ok": False, "error": "Shutdown request not found."}
            req.status = "CANCELLED"
            req.workflow_state = WorkflowState.CONDITION_CLEARED.value
            req.resolved_at = datetime.now()
            db.add(
                ActivityLog(
                    actor_username=actor,
                    action_type="SHUTDOWN_CANCELLED",
                    target_entity=f"Room {req.room_number}",
                    detail=f"Request {req.request_code} cancelled: {reason}",
                    level="INFO",
                )
            )
            return {"ok": True, "request_code": req.request_code, "status": "CANCELLED"}

    def execute_dry_run(self, request_id: int, actor: str = "admin") -> Dict[str, Any]:
        """Executes modular dry-run external device adapter command with HMAC signing & safety circuit lock."""
        with get_session() as db:
            req = db.get(ShutdownRequest, request_id)
            if not req:
                return {"ok": False, "error": "Shutdown request not found."}
            room = db.get(Room, req.room_id)
            if room and (room.occupancy_status != "EMPTY" or room.last_people_count > 0):
                req.status = "CANCELLED"
                req.workflow_state = WorkflowState.CONDITION_CLEARED.value
                req.resolved_at = datetime.now()
                return {
                    "ok": False,
                    "error": f"SAFETY ABORT: Room {req.room_number} state changed to {room.occupancy_status} ({room.last_people_count} people).",
                }

            dev = self.device_mgr.get_device_for_room(req.room_number) or self.device_mgr.get_device_for_room("A-101")
            dev_id = dev["device_id"] if dev else "DEV-SHADOW-A101"
            pkg, err = self.device_mgr.build_command(
                dev_id,
                action="SHUTDOWN_CIRCUITS",
                reason=f"Authorized dry-run shutdown ({req.request_code})",
            )
            if err or not pkg:
                req.status = "FAILED"
                req.workflow_state = WorkflowState.COMMAND_FAILED.value
                return {"ok": False, "error": err or "Command build failure."}

            ack = self.device_mgr.execute_command(pkg, simulate_network=True)
            req.command_signature = pkg["signature"]
            req.device_ack_json = json.dumps({"command": pkg, "ack": ack}, default=str)
            req.status = "EXECUTED_DRY_RUN" if ack.get("success") else "FAILED"
            req.workflow_state = WorkflowState.SHUTDOWN_CONFIRMED.value if ack.get("success") else WorkflowState.COMMAND_FAILED.value
            req.resolved_at = datetime.now()

            db.add(
                ActivityLog(
                    actor_username=actor,
                    action_type="SHUTDOWN_DRY_RUN_EXECUTED",
                    target_entity=f"Room {req.room_number}",
                    detail=f"Dry-run command {req.request_code} executed on {dev_id} (Life-safety circuits remained LOCKED).",
                    level="INFO",
                )
            )
            return {"ok": bool(ack.get("success")), "package": pkg, "ack": ack, "request_code": req.request_code}


shutdown_service = ShutdownService()
