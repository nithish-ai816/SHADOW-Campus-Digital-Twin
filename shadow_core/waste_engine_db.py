"""
SHADOW - Database-Backed Energy Waste Detection Engine & Timetable Evaluator
Implements the exact Section 11 waste-detection intelligence:
1. Checks camera connection -> if unavailable, sets occupancy=UNKNOWN (never EMPTY, never shuts down).
2. Reads real AI occupancy count.
3. Checks current timetable from SQLite using local time.
4. Calculates configured inventory estimated load P_est = sum(n_i * p_i).
5. Tracks continuous duration, enforces grace period & duplicate alert/SMS suppression,
   stores WasteEvent + Alert in DB, and dispatches SMS notifications.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from shadow_core.database import (
    ActivityLog,
    Alert,
    Building,
    Camera,
    ElectricalDevice,
    Floor,
    Room,
    SmsRecipient,
    TimetableEntry,
    WasteEvent,
    get_room_estimated_load,
    get_session,
    get_setting,
)
from shadow_core.email_service import is_local_receiver_online, load_email_config, send_real_email
from shadow_core.sms_service import format_waste_alert_sms, sms_service


class CampusWasteDetector:
    """Persistent state tracker & evaluator bridging AI camera events, Timetable, and SMS."""

    def __init__(self):
        # In-memory continuous empty-room timer per room_number: {room_number: datetime_started}
        self._empty_timers: Dict[str, datetime] = {}

    def check_room_timetable(self, db, room_id: int, now_dt: Optional[datetime] = None) -> Dict[str, Any]:
        """Evaluates whether the room currently has a Scheduled class at local time."""
        if now_dt is None:
            now_dt = datetime.now()
        today_str = now_dt.strftime("%Y-%m-%d")
        now_hhmm = now_dt.strftime("%H:%M")

        entries = (
            db.query(TimetableEntry)
            .filter(
                TimetableEntry.room_id == room_id,
                TimetableEntry.schedule_date.in_([today_str, "DAILY"]),
            )
            .all()
        )
        for e in entries:
            if e.start_time <= now_hhmm < e.end_time:
                if e.status == "Scheduled":
                    return {
                        "is_scheduled": True,
                        "status_label": f"Scheduled ({e.subject})",
                        "subject": e.subject,
                        "faculty": e.faculty_name,
                        "window": f"{e.start_time}-{e.end_time}",
                    }
                elif e.status == "Cancelled":
                    return {
                        "is_scheduled": False,
                        "status_label": "No Class (Cancelled)",
                        "subject": e.subject,
                        "faculty": e.faculty_name,
                        "window": f"{e.start_time}-{e.end_time}",
                    }
        return {
            "is_scheduled": False,
            "status_label": "No Class",
            "subject": "Free / Unscheduled",
            "faculty": "—",
            "window": "Now",
        }

    def evaluate_room(
        self,
        room_number: str,
        camera_connected: bool,
        occupancy_count: Optional[int],
        trigger_sms: bool = False,
        duration_override_min: Optional[float] = None,
        is_demonstration: bool = False,
        device_operating_summary: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Executes the full sensorless waste-detection algorithm for a room and persists state to SQLite.
        Combines camera occupancy, visual device state evidence (ON/OFF/UNKNOWN), inventory wattages, and timetable.
        """
        now_dt = datetime.now()
        threshold_min = float(get_setting("waste_duration_threshold_min", "15"))
        grace_min = float(get_setting("grace_period_min", "5"))
        tariff = float(get_setting("tariff_rate_inr", "8.0"))
        co2_factor = float(get_setting("co2_kg_per_kwh", "0.82"))

        with get_session() as db:
            room = db.query(Room).filter_by(room_number=room_number).first()
            if not room:
                return {"error": f"Room {room_number} not found in database."}
            building = db.get(Building, room.building_id)
            floor_obj = db.get(Floor, room.floor_id)
            b_code = building.code if building else "A"
            floor_num = floor_obj.floor_number if floor_obj else 1

            total_w, inv_load_kw, total_devices = get_room_estimated_load(db, room.id)
            active_devices = db.query(ElectricalDevice).filter_by(room_id=room.id, is_active=True).all()
            tt_info = self.check_room_timetable(db, room.id, now_dt)

            # Determine operating-state adjusted estimated power without guessing UNKNOWN devices
            est_load_kw = inv_load_kw
            detected_dev_count = 0
            dev_state_note = "Inventory-configured nominal wattage (visual operating state unverified without per-device feedback)"
            if device_operating_summary:
                detected_dev_count = int(device_operating_summary.get("total_detected", 0))
                devs_seen = device_operating_summary.get("devices", [])
                if devs_seen:
                    by_cat_states: Dict[str, List[str]] = {}
                    for d in devs_seen:
                        by_cat_states.setdefault(d.get("category", "Other"), []).append(d.get("operating_state", "UNKNOWN"))
                    # Sum(Device Count * Configured Wattage * Operating-State Factor) when visual evidence exists
                    adj_w = 0.0
                    uncertain_cats = []
                    confirmed_on_w = 0.0
                    for d in active_devices:
                        cat_states = by_cat_states.get(d.category, [])
                        if cat_states and all(s in ("ON", "OFF") for s in cat_states):
                            on_ratio = sum(1 for s in cat_states if s == "ON") / float(len(cat_states))
                            cat_w = (d.quantity or 0) * (d.estimated_wattage_w or 0.0) * on_ratio
                            adj_w += cat_w
                            confirmed_on_w += cat_w
                        else:
                            # Visual evidence absent or UNKNOWN -> preserve potential estimate clearly marked uncertain
                            uncertain_cats.append(d.category)
                            adj_w += (d.quantity or 0) * (d.estimated_wattage_w or 0.0)
                    est_load_kw = round(adj_w / 1000.0, 3)
                    sc = device_operating_summary.get("state_counts", {})
                    dev_state_note = (
                        f"Vision devices={detected_dev_count} (ON={sc.get('ON',0)}, OFF={sc.get('OFF',0)}, "
                        f"UNKNOWN={sc.get('UNKNOWN',0)}); confirmed ON={round(confirmed_on_w,1)}W"
                        + (f"; unobserved/uncertain inventory={', '.join(sorted(set(uncertain_cats)))}" if uncertain_cats else "")
                    )

            # STEP 1: Check camera connection
            if not camera_connected or occupancy_count is None:
                # Never classify as EMPTY or trigger shutdown when camera is unavailable
                room.occupancy_status = "UNKNOWN"
                room.waste_status = "UNKNOWN"
                self._empty_timers.pop(room_number, None)
                return {
                    "room_number": room_number,
                    "building_code": b_code,
                    "occupancy_status": "UNKNOWN",
                    "occupancy_count": None,
                    "waste_status": "UNKNOWN",
                    "timetable": tt_info,
                    "estimated_load_kw": est_load_kw,
                    "configured_devices": total_devices,
                    "duration_minutes": 0.0,
                    "estimated_waste_kwh": 0.0,
                    "alert_created": False,
                    "sms_result": None,
                    "note": "Camera unavailable: occupancy marked UNKNOWN. Waste timer & shutdown paused safely.",
                }

            # STEP 2: Read real AI occupancy
            room.last_people_count = int(occupancy_count)

            if occupancy_count > 0:
                # Reset potential waste timer
                self._empty_timers.pop(room_number, None)
                room.occupancy_status = "OCCUPIED"
                room.waste_status = "OCCUPIED"
                # Close any active waste events for this room
                active_events = db.query(WasteEvent).filter_by(room_id=room.id, status="ACTIVE").all()
                for we in active_events:
                    we.status = "CLEARED"
                    we.cleared_at = now_dt
                return {
                    "room_number": room_number,
                    "building_code": b_code,
                    "occupancy_status": "OCCUPIED",
                    "occupancy_count": occupancy_count,
                    "waste_status": "OCCUPIED",
                    "timetable": tt_info,
                    "estimated_load_kw": est_load_kw,
                    "configured_devices": total_devices,
                    "duration_minutes": 0.0,
                    "estimated_waste_kwh": 0.0,
                    "alert_created": False,
                    "sms_result": None,
                    "note": f"Room {room_number} is OCCUPIED ({occupancy_count} people). Waste timer reset.",
                }

            # Occupancy == 0 -> Room is physically EMPTY
            room.occupancy_status = "EMPTY"

            # STEP 3: Scheduled class check (grace period rule)
            if tt_info["is_scheduled"]:
                if room_number not in self._empty_timers:
                    self._empty_timers[room_number] = now_dt
                elapsed_min = duration_override_min if duration_override_min is not None else (
                    (now_dt - self._empty_timers[room_number]).total_seconds() / 60.0
                )
                room.waste_status = "EMPTY_SCHEDULED"
                if elapsed_min <= grace_min:
                    return {
                        "room_number": room_number,
                        "building_code": b_code,
                        "occupancy_status": "EMPTY",
                        "occupancy_count": 0,
                        "waste_status": "EMPTY_SCHEDULED",
                        "timetable": tt_info,
                        "estimated_load_kw": est_load_kw,
                        "configured_devices": total_devices,
                        "duration_minutes": round(elapsed_min, 1),
                        "estimated_waste_kwh": 0.0,
                        "alert_created": False,
                        "sms_result": None,
                        "note": f"Room empty during scheduled slot ({tt_info['subject']}); within {grace_min:.0f} min grace period.",
                    }
                # Past grace period on scheduled class -> still tracks carefully
            else:
                if room_number not in self._empty_timers:
                    self._empty_timers[room_number] = now_dt

            # STEP 4: Unscheduled (or grace expired) + estimated_load_kw > 0
            if est_load_kw <= 0.0:
                room.waste_status = "NORMAL"
                return {
                    "room_number": room_number,
                    "building_code": b_code,
                    "occupancy_status": "EMPTY",
                    "occupancy_count": 0,
                    "waste_status": "NORMAL",
                    "timetable": tt_info,
                    "estimated_load_kw": 0.0,
                    "configured_devices": total_devices,
                    "duration_minutes": 0.0,
                    "estimated_waste_kwh": 0.0,
                    "alert_created": False,
                    "sms_result": None,
                    "note": "Room empty with 0 kW active configured inventory load (Normal).",
                }

            duration_min = (
                float(duration_override_min)
                if duration_override_min is not None
                else round((now_dt - self._empty_timers[room_number]).total_seconds() / 60.0, 2)
            )
            est_waste_kwh = round(est_load_kw * (duration_min / 60.0), 3)
            est_cost_inr = round(est_waste_kwh * tariff, 2)
            est_co2_kg = round(est_waste_kwh * co2_factor, 2)

            if duration_min < threshold_min:
                room.waste_status = "EMPTY_MONITORING"
                return {
                    "room_number": room_number,
                    "building_code": b_code,
                    "occupancy_status": "EMPTY",
                    "occupancy_count": 0,
                    "waste_status": "EMPTY_MONITORING",
                    "timetable": tt_info,
                    "estimated_load_kw": est_load_kw,
                    "configured_devices": total_devices,
                    "duration_minutes": duration_min,
                    "estimated_waste_kwh": est_waste_kwh,
                    "alert_created": False,
                    "sms_result": None,
                    "note": f"Tracking empty duration ({duration_min:.1f}/{threshold_min:.0f} min threshold).",
                }

            # THRESHOLD EXCEEDED -> POTENTIAL WASTE EVENT + ALERT + SMS
            room.waste_status = "POTENTIAL_WASTE"

            # Avoid duplicate active WasteEvent / Alert spam within same continuous event
            existing_alert = (
                db.query(Alert)
                .filter(Alert.room_id == room.id, Alert.is_acknowledged == False)
                .order_by(Alert.created_at.desc())
                .first()
            )
            created_alert_id = None
            alert_created = False

            if not existing_alert or is_demonstration:
                we = WasteEvent(
                    room_id=room.id,
                    occupancy_count=0,
                    timetable_status=tt_info["status_label"],
                    estimated_load_kw=est_load_kw,
                    duration_minutes=duration_min,
                    estimated_waste_kwh=est_waste_kwh,
                    estimated_cost_inr=est_cost_inr,
                    estimated_co2_kg=est_co2_kg,
                    threshold_minutes=threshold_min,
                    status="ACTIVE",
                    is_demonstration=is_demonstration,
                )
                db.add(we)

                alert_code = f"ALT-{room_number}-{uuid.uuid4().hex[:6].upper()}"
                alert_msg = (
                    f"{'[DEMO] ' if is_demonstration else ''}Block {b_code} Floor {floor_num} Room {room_number}: "
                    f"Occupancy=0, Schedule={tt_info['status_label']}, Est. Power={est_load_kw:.3f} kW "
                    f"(Configured={total_devices}, VisionDetected={detected_dev_count}; {dev_state_note}) "
                    f"for {duration_min:.1f} min -> Est. Potential Waste: {est_waste_kwh:.3f} kWh."
                )
                al = Alert(
                    alert_code=alert_code,
                    building_code=b_code,
                    room_id=room.id,
                    room_number=room_number,
                    category="Potential Energy Waste",
                    priority="High",
                    occupancy_count=0,
                    timetable_status=tt_info["status_label"],
                    estimated_load_kw=est_load_kw,
                    waste_duration_min=duration_min,
                    estimated_waste_kwh=est_waste_kwh,
                    message=alert_msg,
                    sms_status="PENDING",
                    is_demonstration=is_demonstration,
                )
                db.add(al)
                db.flush()
                created_alert_id = al.id
                alert_created = True
                db.add(
                    ActivityLog(
                        actor_username="waste_engine",
                        action_type="WASTE_EVENT_DETECTED",
                        target_entity=f"Room {room_number}",
                        detail=alert_msg,
                        level="WARNING",
                    )
                )
            else:
                created_alert_id = existing_alert.id

            # Commit DB alert before external SMS/Email HTTP calls
            recipients = (
                db.query(SmsRecipient)
                .filter(
                    SmsRecipient.is_active == True,
                    SmsRecipient.building_scope.in_(["ALL", b_code]),
                )
                .all()
            )
            rec_tuples = [(r.id, r.name, r.mobile_number) for r in recipients]

        sms_results = []
        email_result = None
        if trigger_sms and rec_tuples:
            sms_body = format_waste_alert_sms(
                block_code=b_code,
                room_number=room_number,
                occupancy=0,
                schedule_status=tt_info["status_label"],
                estimated_load_kw=est_load_kw,
                duration_min=duration_min,
                estimated_waste_kwh=est_waste_kwh,
            )
            msg_type = "DEMO_ALERT" if is_demonstration else "REAL_DETECTED_EVENT"
            for rid, rname, rnum in rec_tuples:
                res = sms_service.send_sms(
                    recipient_number=rnum,
                    message_body=sms_body,
                    message_type=msg_type,
                    room_number=room_number,
                    alert_id=created_alert_id,
                    recipient_name=rname,
                    recipient_id=rid,
                    enforce_dedup=(not is_demonstration),
                )
                sms_results.append({"recipient": rnum, **res})

        if trigger_sms and alert_created:
            try:
                em_cfg = load_email_config()
                em_rcpt = str(em_cfg.get("test_recipient", "")).strip()
                if is_local_receiver_online():
                    email_result = send_real_email(
                        smtp_host="127.0.0.1",
                        smtp_port=1025,
                        smtp_user="",
                        smtp_pass="",
                        sender=str(em_cfg.get("sender_email") or "shadow@campus.local"),
                        recipient=em_rcpt or "faculty@campus.local",
                        subject=f"SHADOW ALERT — Block {b_code} Floor {floor_num} Room {room_number} ({est_waste_kwh:.2f} kWh)",
                        body=alert_msg,
                        actor="waste_engine",
                    )
                elif em_rcpt and str(em_cfg.get("smtp_password", "")).strip():
                    email_result = send_real_email(
                        smtp_host=str(em_cfg.get("smtp_host", "smtp.gmail.com")),
                        smtp_port=int(em_cfg.get("smtp_port", 587)),
                        smtp_user=str(em_cfg.get("smtp_username", "")),
                        smtp_pass=str(em_cfg.get("smtp_password", "")),
                        sender=str(em_cfg.get("sender_email", "")),
                        recipient=em_rcpt,
                        subject=f"SHADOW ALERT — Block {b_code} Floor {floor_num} Room {room_number} ({est_waste_kwh:.2f} kWh)",
                        body=alert_msg,
                        actor="waste_engine",
                    )
            except Exception:
                email_result = None

        return {
            "room_number": room_number,
            "building_code": b_code,
            "floor_number": floor_num,
            "occupancy_status": "EMPTY",
            "occupancy_count": 0,
            "waste_status": "POTENTIAL_WASTE",
            "timetable": tt_info,
            "estimated_load_kw": est_load_kw,
            "configured_devices": total_devices,
            "detected_devices": detected_dev_count,
            "device_state_note": dev_state_note,
            "duration_minutes": duration_min,
            "estimated_waste_kwh": est_waste_kwh,
            "estimated_cost_inr": est_cost_inr,
            "estimated_co2_kg": est_co2_kg,
            "alert_created": alert_created,
            "alert_id": created_alert_id,
            "sms_results": sms_results,
            "email_result": email_result,
            "note": f"Potential energy waste detected: {est_waste_kwh:.2f} kWh estimated over {duration_min:.1f} min.",
        }


waste_detector = CampusWasteDetector()
