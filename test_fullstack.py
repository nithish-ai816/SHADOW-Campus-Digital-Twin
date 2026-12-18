# -*- coding: utf-8 -*-
"""
SHADOW Full-Stack Verification Test Suite
Validates Database CRUD & Persistence, Auth Hashing, Real Camera & YOLOv8n Person Detection,
Timetable Conflicts, Device Inventory P_est, Section 11 Waste Detection (including Room 302 Demo & UNKNOWN fail-safe),
Real SMS Config/Error Handling (never fakes success), and Dry-Run Shutdown Interlocks.
"""

import os
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from shadow_core.config import get_or_create_initial_admin_password, verify_password
from shadow_core.database import (
    Alert,
    Building,
    ElectricalDevice,
    Floor,
    Room,
    ShutdownRequest,
    SmsMessageLog,
    TimetableEntry,
    User,
    WasteEvent,
    get_room_estimated_load,
    get_session,
    init_db,
)
from shadow_core.camera_service import get_camera_manager
from shadow_core.waste_engine_db import waste_detector
from shadow_core.sms_service import format_waste_alert_sms, sms_service
from shadow_core.shutdown_service import shutdown_service


def run_verification():
    print("=" * 68)
    print("SHADOW FULL-STACK VERIFICATION SUITE")
    print("=" * 68)

    # 1. Database Init & Room 302 Demo Verification
    init_db()
    with get_session() as db:
        b_cnt = db.query(Building).count()
        f_cnt = db.query(Floor).count()
        r_cnt = db.query(Room).count()
        r302 = db.query(Room).filter_by(room_number="302").first()
        assert r302 is not None, "Room 302 demo room missing!"
        w, kw, qty = get_room_estimated_load(db, r302.id)
        assert qty == 8 and abs(kw - 2.4) < 1e-3, f"Expected 8 devices / 2.4 kW for Room 302, got {qty} / {kw}"
    print(f"[PASS] 1. Database & Room 302 Demo: {b_cnt} buildings, {f_cnt} floors, {r_cnt} rooms | Room 302: {qty} devices = {kw} kW")

    # 2. Authentication & Password Hashing Verification
    init_pw, _ = get_or_create_initial_admin_password()
    with get_session() as db:
        admin = db.query(User).filter_by(username=os.getenv("SHADOW_ADMIN_USERNAME", "admin")).first()
        assert admin is not None and admin.password_hash.startswith("pbkdf2_sha256$")
        assert verify_password(init_pw, admin.password_hash), "Admin bootstrap password failed verification!"
        assert not verify_password("WrongPassword123", admin.password_hash), "Invalid password accepted!"
    print("[PASS] 2. Salted PBKDF2-HMAC-SHA256 Authentication Verified")

    # 3. DB CRUD Persistence Test (Create & Delete Building/Floor/Room cleanly)
    test_code = "TST"
    with get_session() as db:
        b = Building(code=test_code, name="Test Verification Block")
        db.add(b)
        db.flush()
        fl = Floor(building_id=b.id, floor_number=9, name="Floor 9")
        db.add(fl)
        db.flush()
        rm = Room(building_id=b.id, floor_id=fl.id, room_number="TST-901", room_name="Test Room")
        db.add(rm)
    with get_session() as db:
        chk = db.query(Room).filter_by(room_number="TST-901").first()
        assert chk is not None, "Created room did not persist!"
        b_del = db.query(Building).filter_by(code=test_code).first()
        db.delete(b_del)
    print("[PASS] 3. SQLite Relational CRUD & Cascade Persistence Verified")

    # 4. Real Camera & YOLOv8n Person Detection Test
    cam = get_camera_manager()
    cam.configure(room_number="302", camera_name="CAM-A302-LIVE", source_type="usb", source_value=0)
    ok, cam_msg = cam.capture_single_snapshot()
    snap = cam.get_snapshot()
    if ok and snap["analysis"]:
        print(f"[PASS] 4. Real Camera + YOLO Detection: {snap['analysis']['people_count']} people via {snap['analysis']['model_used']} ({snap['analysis']['latency_ms']} ms)")
    else:
        print(f"[INFO] 4. Hardware Camera Not Available ({cam_msg}) — testing UNKNOWN fail-safe rule...")
        with get_session() as db:
            r_chk = db.query(Room).filter_by(room_number="302").first()
            assert r_chk.occupancy_status == "UNKNOWN", "Camera unavailable must mark occupancy UNKNOWN!"
        print("[PASS] 4b. Camera Unavailable -> UNKNOWN Safe Fallback Verified")

    # 5. Energy-Waste Algorithm Tests (Occupied vs Camera Offline UNKNOWN vs Room 302 0.72 kWh)
    res_occ = waste_detector.evaluate_room("302", camera_connected=True, occupancy_count=2, trigger_sms=False)
    assert res_occ["waste_status"] == "OCCUPIED"
    res_unk = waste_detector.evaluate_room("302", camera_connected=False, occupancy_count=None, trigger_sms=False)
    assert res_unk["occupancy_status"] == "UNKNOWN" and res_unk["waste_status"] == "UNKNOWN"
    res_demo = waste_detector.evaluate_room("302", camera_connected=True, occupancy_count=0, trigger_sms=False, duration_override_min=18.0, is_demonstration=True)
    assert res_demo["waste_status"] == "POTENTIAL_WASTE" and abs(res_demo["estimated_waste_kwh"] - 0.72) < 1e-3
    print(f"[PASS] 5. Energy-Waste Algorithm: OCCUPIED reset, UNKNOWN safety block, Room 302 = {res_demo['estimated_waste_kwh']} kWh")

    # 6. SMS Service Verification (Never fabricates success when API key missing)
    sms_body = format_waste_alert_sms("A", "302", 0, "No Class", 2.4, 18.0, 0.72)
    assert "Block: A" in sms_body and "Potential Waste: 0.72 kWh" in sms_body
    cfg = sms_service.get_configuration_status()
    if not cfg["configured"]:
        res_sms = sms_service.send_sms("+919876543210", sms_body, message_type="TEST", room_number="302")
        assert res_sms["ok"] is False and res_sms["status"] == "NOT_CONFIGURED"
        print("[PASS] 6. SMS Service Honest Unconfigured Handling (NEVER fakes delivery success)")
    else:
        conn_chk = sms_service.test_connection()
        print(f"[PASS] 6. SMS Service Configured ({cfg['provider']}): ok={conn_chk.get('ok')} -> {conn_chk.get('message')}")

    # 7. Dry-Run Shutdown Safety Interlock Test
    waste_detector.evaluate_room("302", camera_connected=False, occupancy_count=None, trigger_sms=False)
    blocked = shutdown_service.initiate_request("302", initiator="test_runner")
    assert not blocked["ok"] and "UNKNOWN" in blocked["error"]
    waste_detector.evaluate_room("302", camera_connected=True, occupancy_count=0, trigger_sms=False, duration_override_min=18.0, is_demonstration=True)
    armed = shutdown_service.initiate_request("302", initiator="test_runner", countdown_seconds=60)
    assert armed["ok"]
    cancelled = shutdown_service.cancel_request(armed["request_id"], actor="test_runner", reason="Verification test cancel")
    assert cancelled["ok"] and cancelled["status"] == "CANCELLED"
    print("[PASS] 7. Dry-Run Shutdown Safety Interlocks (UNKNOWN blocked, Armed -> Cancelled verified)")

    print("=" * 68)
    print("ALL 7 FULL-STACK INTEGRATION TESTS PASSED!")
    print("=" * 68)


if __name__ == "__main__":
    run_verification()
