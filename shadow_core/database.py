"""
SHADOW - SQLAlchemy Relational Database Layer (SQLite)
Implements persistent storage for all 15 SHADOW entities with foreign keys,
timestamps, validation, initial demonstration seeding (Block A -> Floor 3 -> Room 302),
and atomic CRUD operations.
"""

from __future__ import annotations

import json
import os
import shutil
import uuid
from contextlib import contextmanager
from datetime import datetime, date
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event,
    func,
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

from shadow_core.config import (
    BACKUPS_DIR,
    BASE_DIR,
    DATABASE_URL,
    DB_PATH,
    get_or_create_initial_admin_password,
    hash_password,
)

Base = declarative_base()

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30},
    echo=False,
    future=True,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)


@contextmanager
def get_session():
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# =====================================================================
# ORM MODELS (15 PERSISTENT TABLES)
# =====================================================================

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    full_name = Column(String(120), nullable=False)
    email = Column(String(160), nullable=False)
    phone = Column(String(32), default="")
    role = Column(String(40), nullable=False, default="Viewer")  # Admin | Facility Manager | Faculty | Viewer
    password_hash = Column(String(256), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.now, nullable=False)


class Building(Base):
    __tablename__ = "buildings"
    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(20), unique=True, nullable=False)  # e.g., "A", "B", "C"
    name = Column(String(120), nullable=False)              # e.g., "Block A - Academic Wing"
    description = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    floors = relationship("Floor", back_populates="building", cascade="all, delete-orphan")
    rooms = relationship("Room", back_populates="building", cascade="all, delete-orphan")


class Floor(Base):
    __tablename__ = "floors"
    id = Column(Integer, primary_key=True, index=True)
    building_id = Column(Integer, ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False)
    floor_number = Column(Integer, nullable=False)
    name = Column(String(80), nullable=False)  # e.g., "Floor 3 (Third Floor)"
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    building = relationship("Building", back_populates="floors")
    rooms = relationship("Room", back_populates="floor", cascade="all, delete-orphan")


class Room(Base):
    __tablename__ = "rooms"
    id = Column(Integer, primary_key=True, index=True)
    building_id = Column(Integer, ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False)
    floor_id = Column(Integer, ForeignKey("floors.id", ondelete="CASCADE"), nullable=False)
    room_number = Column(String(32), unique=True, nullable=False, index=True)  # e.g., "302", "A-101"
    room_name = Column(String(120), nullable=False)
    capacity = Column(Integer, default=40, nullable=False)
    occupancy_status = Column(String(40), default="UNKNOWN", nullable=False)   # OCCUPIED | EMPTY | UNKNOWN
    waste_status = Column(String(40), default="NORMAL", nullable=False)        # OCCUPIED | EMPTY_SCHEDULED | POTENTIAL_WASTE | NORMAL | UNKNOWN | OFFLINE
    last_people_count = Column(Integer, default=0, nullable=False)
    voltage_v = Column(Float, default=230.0, nullable=False)
    is_demo_data = Column(Boolean, default=False, nullable=False)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    building = relationship("Building", back_populates="rooms")
    floor = relationship("Floor", back_populates="rooms")
    cameras = relationship("Camera", back_populates="room", cascade="all, delete-orphan")
    devices = relationship("ElectricalDevice", back_populates="room", cascade="all, delete-orphan")
    timetables = relationship("TimetableEntry", back_populates="room", cascade="all, delete-orphan")
    occupancy_events = relationship("OccupancyEvent", back_populates="room", cascade="all, delete-orphan")
    waste_events = relationship("WasteEvent", back_populates="room", cascade="all, delete-orphan")
    alerts = relationship("Alert", back_populates="room", cascade="all, delete-orphan")
    shutdown_requests = relationship("ShutdownRequest", back_populates="room", cascade="all, delete-orphan")


class Camera(Base):
    __tablename__ = "cameras"
    id = Column(Integer, primary_key=True, index=True)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    camera_name = Column(String(80), unique=True, nullable=False)
    source_type = Column(String(32), default="usb", nullable=False)  # usb | rtsp | video_file | synthetic
    source_uri = Column(String(256), default="0")
    device_index = Column(Integer, default=0)
    is_authorized = Column(Boolean, default=True, nullable=False)
    connection_status = Column(String(32), default="DISCONNECTED", nullable=False)  # CONNECTED | DISCONNECTED | UNAVAILABLE | ERROR
    last_error = Column(Text, default="")
    last_frame_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    room = relationship("Room", back_populates="cameras")
    occupancy_events = relationship("OccupancyEvent", back_populates="camera")


class ElectricalDevice(Base):
    __tablename__ = "electrical_devices"
    id = Column(Integer, primary_key=True, index=True)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    device_name = Column(String(120), nullable=False)
    category = Column(String(64), nullable=False)  # Ceiling Fan | LED Light | Air Conditioner | Projector | Computer | Lab Equipment | Other
    quantity = Column(Integer, default=1, nullable=False)
    estimated_wattage_w = Column(Float, default=60.0, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    room = relationship("Room", back_populates="devices")

    @property
    def total_watts(self) -> float:
        return round((self.quantity or 0) * (self.estimated_wattage_w or 0.0), 2) if self.is_active else 0.0

    @property
    def total_kw(self) -> float:
        return round(self.total_watts / 1000.0, 4)


class TimetableEntry(Base):
    __tablename__ = "timetable"
    id = Column(Integer, primary_key=True, index=True)
    building_id = Column(Integer, ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False)
    floor_id = Column(Integer, ForeignKey("floors.id", ondelete="CASCADE"), nullable=False)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    subject = Column(String(140), nullable=False)
    faculty_name = Column(String(120), nullable=False)
    schedule_date = Column(String(20), nullable=False)   # YYYY-MM-DD or "DAILY"
    start_time = Column(String(10), nullable=False)      # HH:MM
    end_time = Column(String(10), nullable=False)        # HH:MM
    status = Column(String(32), default="Scheduled", nullable=False)  # Scheduled | Free | Cancelled
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    room = relationship("Room", back_populates="timetables")


class OccupancyEvent(Base):
    __tablename__ = "occupancy_events"
    id = Column(Integer, primary_key=True, index=True)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    camera_id = Column(Integer, ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True)
    detected_people_count = Column(Integer, default=0, nullable=False)
    occupancy_status = Column(String(32), nullable=False)  # OCCUPIED | EMPTY | UNKNOWN
    confidence = Column(Float, default=0.0, nullable=False)
    source_mode = Column(String(64), default="USB Webcam")
    model_used = Column(String(64), default="YOLOv8n")
    is_demonstration = Column(Boolean, default=False, nullable=False)
    note = Column(Text, default="")
    detected_at = Column(DateTime, default=datetime.now, nullable=False, index=True)

    room = relationship("Room", back_populates="occupancy_events")
    camera = relationship("Camera", back_populates="occupancy_events")


class WasteEvent(Base):
    __tablename__ = "waste_events"
    id = Column(Integer, primary_key=True, index=True)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    occupancy_count = Column(Integer, default=0, nullable=False)
    timetable_status = Column(String(64), default="No Class", nullable=False)
    estimated_load_kw = Column(Float, default=0.0, nullable=False)
    duration_minutes = Column(Float, default=0.0, nullable=False)
    estimated_waste_kwh = Column(Float, default=0.0, nullable=False)
    estimated_cost_inr = Column(Float, default=0.0, nullable=False)
    estimated_co2_kg = Column(Float, default=0.0, nullable=False)
    threshold_minutes = Column(Float, default=15.0, nullable=False)
    status = Column(String(32), default="ACTIVE", nullable=False)  # ACTIVE | CLEARED | ACKNOWLEDGED
    is_demonstration = Column(Boolean, default=False, nullable=False)
    detected_at = Column(DateTime, default=datetime.now, nullable=False, index=True)
    cleared_at = Column(DateTime, nullable=True)

    room = relationship("Room", back_populates="waste_events")


class Alert(Base):
    __tablename__ = "alerts"
    id = Column(Integer, primary_key=True, index=True)
    alert_code = Column(String(32), unique=True, nullable=False, index=True)
    building_code = Column(String(20), nullable=False)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    room_number = Column(String(32), nullable=False)
    category = Column(String(64), default="Potential Energy Waste", nullable=False)
    priority = Column(String(24), default="High", nullable=False)  # Critical | High | Warning | Info
    occupancy_count = Column(Integer, default=0, nullable=False)
    timetable_status = Column(String(64), default="No Class", nullable=False)
    estimated_load_kw = Column(Float, default=0.0, nullable=False)
    waste_duration_min = Column(Float, default=0.0, nullable=False)
    estimated_waste_kwh = Column(Float, default=0.0, nullable=False)
    message = Column(Text, nullable=False)
    sms_status = Column(String(32), default="PENDING", nullable=False)  # PENDING | SUBMITTED | DELIVERED | FAILED | SKIPPED
    is_read = Column(Boolean, default=False, nullable=False)
    is_acknowledged = Column(Boolean, default=False, nullable=False)
    acknowledged_by = Column(String(64), nullable=True)
    acknowledged_at = Column(DateTime, nullable=True)
    is_demonstration = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.now, nullable=False, index=True)

    room = relationship("Room", back_populates="alerts")


class SmsRecipient(Base):
    __tablename__ = "sms_recipients"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    role = Column(String(64), default="Faculty Coordinator", nullable=False)
    mobile_number = Column(String(20), nullable=False)
    building_scope = Column(String(20), default="ALL", nullable=False)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.now, nullable=False)


class SmsMessageLog(Base):
    __tablename__ = "sms_message_history"
    id = Column(Integer, primary_key=True, index=True)
    recipient_id = Column(Integer, ForeignKey("sms_recipients.id", ondelete="SET NULL"), nullable=True)
    recipient_number = Column(String(20), nullable=False)
    recipient_name = Column(String(120), default="")
    room_number = Column(String(32), default="")
    alert_id = Column(Integer, ForeignKey("alerts.id", ondelete="SET NULL"), nullable=True)
    message_body = Column(Text, nullable=False)
    message_type = Column(String(32), default="TEST", nullable=False)  # TEST | DEMO_ALERT | REAL_DETECTED_EVENT
    provider_name = Column(String(40), default="fast2sms", nullable=False)
    provider_message_id = Column(String(128), default="")
    delivery_status = Column(String(32), default="FAILED", nullable=False)  # SUBMITTED | DELIVERED | FAILED | REJECTED | NOT_CONFIGURED
    provider_raw_response = Column(Text, default="")
    error_detail = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.now, nullable=False, index=True)


class ShutdownRequest(Base):
    __tablename__ = "shutdown_requests"
    id = Column(Integer, primary_key=True, index=True)
    request_code = Column(String(32), unique=True, nullable=False)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    room_number = Column(String(32), nullable=False)
    alert_id = Column(Integer, ForeignKey("alerts.id", ondelete="SET NULL"), nullable=True)
    workflow_state = Column(String(64), default="Shutdown command pending", nullable=False)
    safety_check_passed = Column(Boolean, default=False, nullable=False)
    countdown_seconds = Column(Integer, default=60, nullable=False)
    initiator = Column(String(64), default="admin", nullable=False)
    status = Column(String(32), default="PENDING", nullable=False)  # PENDING | COUNTDOWN | CANCELLED | EXECUTED_DRY_RUN | FAILED
    command_signature = Column(String(128), default="")
    is_dry_run = Column(Boolean, default=True, nullable=False)
    device_ack_json = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.now, nullable=False, index=True)
    resolved_at = Column(DateTime, nullable=True)

    room = relationship("Room", back_populates="shutdown_requests")


class ActivityLog(Base):
    __tablename__ = "activity_logs"
    id = Column(Integer, primary_key=True, index=True)
    actor_username = Column(String(64), default="system", nullable=False)
    action_type = Column(String(64), nullable=False)
    target_entity = Column(String(120), default="")
    detail = Column(Text, default="")
    level = Column(String(20), default="INFO", nullable=False)  # INFO | WARNING | ERROR | SECURITY
    created_at = Column(DateTime, default=datetime.now, nullable=False, index=True)


class DeviceDetectionEvent(Base):
    __tablename__ = "device_detection_events"
    id = Column(Integer, primary_key=True, index=True)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    camera_id = Column(Integer, ForeignKey("cameras.id", ondelete="SET NULL"), nullable=True)
    total_detected = Column(Integer, default=0, nullable=False)
    counts_json = Column(Text, default="{}", nullable=False)
    state_json = Column(Text, default="{}", nullable=False)
    avg_confidence = Column(Float, default=0.0, nullable=False)
    model_used = Column(String(96), default="YOLOv8n", nullable=False)
    is_demonstration = Column(Boolean, default=False, nullable=False)
    detected_at = Column(DateTime, default=datetime.now, nullable=False, index=True)

    room = relationship("Room")
    camera = relationship("Camera")


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key = Column(String(80), primary_key=True)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)


# =====================================================================
# INITIALIZATION & SEEDING
# =====================================================================

DEFAULT_SETTINGS_MAP = {
    "campus_name": "Campus Institute of Technology",
    "confidence_threshold": "0.40",
    "confirmation_interval_sec": "10",
    "waste_duration_threshold_min": "15",
    "grace_period_min": "5",
    "sms_cooldown_min": "15",
    "tariff_rate_inr": "8.00",
    "co2_kg_per_kwh": "0.82",
    "countdown_seconds": "60",
    "sms_provider": os.getenv("SHADOW_SMS_PROVIDER", "fast2sms"),
}


def init_db() -> None:
    """Create all tables and populate baseline campus + Room 302 demonstration scenario if empty."""
    Base.metadata.create_all(bind=engine)
    with get_session() as db:
        # 1. Settings
        for k, v in DEFAULT_SETTINGS_MAP.items():
            if not db.get(SystemSetting, k):
                db.add(SystemSetting(key=k, value=str(v)))

        # 2. Initial Admin User (secure PBKDF2-HMAC-SHA256)
        admin_username = os.getenv("SHADOW_ADMIN_USERNAME", "admin").strip() or "admin"
        admin_email = os.getenv("SHADOW_ADMIN_EMAIL", "admin@shadow.campus.edu").strip()
        if db.query(User).count() == 0:
            raw_pw, _ = get_or_create_initial_admin_password()
            db.add(
                User(
                    username=admin_username,
                    full_name="Campus Administrator",
                    email=admin_email,
                    phone=os.getenv("SHADOW_DEFAULT_ALERT_MOBILE", ""),
                    role="Admin",
                    password_hash=hash_password(raw_pw),
                    is_active=True,
                )
            )
            db.add(
                ActivityLog(
                    actor_username="system",
                    action_type="BOOTSTRAP_ADMIN",
                    target_entity=admin_username,
                    detail="Initial administrator account created with salted PBKDF2-HMAC-SHA256 hash.",
                    level="SECURITY",
                )
            )

        # 3. Seed Campus Hierarchy if empty (preserving existing SHADOW blocks A, B, C + Block A Floor 3 Room 302 demo)
        if db.query(Building).count() == 0:
            b_a = Building(code="A", name="Block A - Academic & CS Wing", description="Main lecture & computing block")
            b_b = Building(code="B", name="Block B - Engineering Sciences", description="Departmental seminar halls and labs")
            b_c = Building(code="C", name="Block C - Innovation & Research", description="Multipurpose auditorium & studios")
            db.add_all([b_a, b_b, b_c])
            db.flush()

            f_a1 = Floor(building_id=b_a.id, floor_number=1, name="Floor 1 (Ground)")
            f_a3 = Floor(building_id=b_a.id, floor_number=3, name="Floor 3 (Third Floor)")
            f_b1 = Floor(building_id=b_b.id, floor_number=1, name="Floor 1 (Ground)")
            f_c1 = Floor(building_id=b_c.id, floor_number=1, name="Floor 1 (Ground)")
            db.add_all([f_a1, f_a3, f_b1, f_c1])
            db.flush()

            # Demonstration Room 302 (Block A -> Floor 3 -> Room 302)
            # Exact demo profile: 0 occupants, No Class, 8 devices = 2.4 kW, 18 min -> 0.72 kWh
            r302 = Room(
                building_id=b_a.id,
                floor_id=f_a3.id,
                room_number="302",
                room_name="Room 302 - Smart Lecture Hall (Demo)",
                capacity=60,
                occupancy_status="EMPTY",
                waste_status="POTENTIAL_WASTE",
                last_people_count=0,
                voltage_v=230.0,
                is_demo_data=True,
            )
            db.add(r302)
            db.flush()

            # 8 Devices totaling 2400 W (2.4 kW): 4 Fans (75W=300W) + 2 LED Panels (100W=200W) + 1 Projector (300W) + 1 AC (1600W)
            db.add_all([
                ElectricalDevice(room_id=r302.id, device_name="Ceiling Fan", category="Ceiling Fan", quantity=4, estimated_wattage_w=75.0, is_active=True),
                ElectricalDevice(room_id=r302.id, device_name="LED Twin-Batten Fixture", category="LED Light", quantity=2, estimated_wattage_w=100.0, is_active=True),
                ElectricalDevice(room_id=r302.id, device_name="Classroom Smart Projector", category="Projector", quantity=1, estimated_wattage_w=300.0, is_active=True),
                ElectricalDevice(room_id=r302.id, device_name="Split Air Conditioner (1.5T)", category="Air Conditioner", quantity=1, estimated_wattage_w=1600.0, is_active=True),
            ])
            db.add(
                Camera(
                    room_id=r302.id,
                    camera_name="CAM-A302-LIVE",
                    source_type="usb",
                    source_uri="0",
                    device_index=0,
                    is_authorized=True,
                    connection_status="DISCONNECTED",
                )
            )

            # Sample historical demonstration waste event & alert for Room 302
            db.add(
                WasteEvent(
                    room_id=r302.id,
                    occupancy_count=0,
                    timetable_status="No Class",
                    estimated_load_kw=2.4,
                    duration_minutes=18.0,
                    estimated_waste_kwh=0.72,
                    estimated_cost_inr=5.76,
                    estimated_co2_kg=0.59,
                    threshold_minutes=15.0,
                    status="ACTIVE",
                    is_demonstration=True,
                )
            )
            db.add(
                Alert(
                    alert_code="ALT-DEMO-302",
                    building_code="A",
                    room_id=r302.id,
                    room_number="302",
                    category="Potential Energy Waste (Demo)",
                    priority="High",
                    occupancy_count=0,
                    timetable_status="No Class",
                    estimated_load_kw=2.4,
                    waste_duration_min=18.0,
                    estimated_waste_kwh=0.72,
                    message="[Demonstration Data] Block A Room 302 unoccupied (0 occupants) with No Class scheduled. 8 configured devices (2.4 kW) running for 18 min -> Est. Waste: 0.72 kWh.",
                    sms_status="PENDING",
                    is_read=False,
                    is_acknowledged=False,
                    is_demonstration=True,
                )
            )

            # Preserve classic SHADOW rooms A-101..C-104 from existing JSON if present
            seed_rooms = [
                ("A-101", "Lecture Hall A-101", b_a.id, f_a1.id, 40, "EMPTY", "POTENTIAL_WASTE", 0, 4, 6, 1, 1, "A101_empty_room_energy_waste.mp4"),
                ("A-102", "Lecture Hall A-102", b_a.id, f_a1.id, 40, "OCCUPIED", "OCCUPIED", 24, 4, 6, 1, 1, "A102_lecture_session_occupied.mp4"),
                ("A-103", "Lecture Hall A-103", b_a.id, f_a1.id, 40, "EMPTY", "EMPTY_SCHEDULED", 0, 4, 8, 1, 1, "A103_evening_afterhours_waste.mp4"),
                ("A-104", "Computing Lab A-104", b_a.id, f_a1.id, 40, "OCCUPIED", "OCCUPIED", 32, 6, 12, 1, 2, "A104_high_power_empty_lab.mp4"),
                ("B-101", "Seminar Room B-101", b_b.id, f_b1.id, 35, "OCCUPIED", "OCCUPIED", 19, 4, 6, 1, 1, "B101_morning_lecture_normal.mp4"),
                ("B-103", "Electronics Lab B-103", b_b.id, f_b1.id, 35, "EMPTY", "POTENTIAL_WASTE", 0, 4, 8, 1, 1, "B103_lab_ended_unattended.mp4"),
                ("C-101", "Studio C-101", b_c.id, f_c1.id, 30, "EMPTY", "NORMAL", 0, 3, 6, 1, 0, "C101_lunch_break_clean_standby.mp4"),
                ("C-103", "Seminar Hall C-103", b_c.id, f_c1.id, 60, "OCCUPIED", "OCCUPIED", 42, 6, 10, 1, 1, "C103_seminar_hall_high_occupancy.mp4"),
            ]
            for rnum, rname, bid, fid, cap, occ_s, wst_s, p_cnt, nf, nl, np, nac, vid in seed_rooms:
                rm = Room(
                    building_id=bid,
                    floor_id=fid,
                    room_number=rnum,
                    room_name=rname,
                    capacity=cap,
                    occupancy_status=occ_s,
                    waste_status=wst_s,
                    last_people_count=p_cnt,
                    voltage_v=230.0,
                    is_demo_data=True,
                )
                db.add(rm)
                db.flush()
                devs = [
                    ElectricalDevice(room_id=rm.id, device_name="Ceiling Fan", category="Ceiling Fan", quantity=nf, estimated_wattage_w=75.0, is_active=True),
                    ElectricalDevice(room_id=rm.id, device_name="LED Tube Light", category="LED Light", quantity=nl, estimated_wattage_w=40.0, is_active=True),
                ]
                if np > 0:
                    devs.append(ElectricalDevice(room_id=rm.id, device_name="Classroom Projector", category="Projector", quantity=np, estimated_wattage_w=250.0, is_active=True))
                if nac > 0:
                    devs.append(ElectricalDevice(room_id=rm.id, device_name="Split Air Conditioner", category="Air Conditioner", quantity=nac, estimated_wattage_w=1500.0, is_active=True))
                db.add_all(devs)
                db.add(
                    Camera(
                        room_id=rm.id,
                        camera_name=f"CAM-{rnum.replace('-', '')}",
                        source_type="video_file",
                        source_uri=f"assets/{vid}",
                        device_index=0,
                        is_authorized=True,
                        connection_status="CONNECTED",
                    )
                )

            # Seed sample timetable entries (leaving Room 302 explicitly FREE / No Class right now!)
            today_str = date.today().strftime("%Y-%m-%d")
            a102 = db.query(Room).filter_by(room_number="A-102").first()
            b101 = db.query(Room).filter_by(room_number="B-101").first()
            if a102:
                db.add(TimetableEntry(
                    building_id=b_a.id, floor_id=f_a1.id, room_id=a102.id,
                    subject="CS301 - Artificial Intelligence", faculty_name="Dr. Priya Sharma",
                    schedule_date="DAILY", start_time="09:00", end_time="17:00", status="Scheduled"
                ))
            if b101:
                db.add(TimetableEntry(
                    building_id=b_b.id, floor_id=f_b1.id, room_id=b101.id,
                    subject="EE204 - Power Electronics", faculty_name="Prof. Rajesh Kumar",
                    schedule_date="DAILY", start_time="09:00", end_time="16:30", status="Scheduled"
                ))
            # Add a cancelled / free slot on Room 302 for clarity in timetable UI
            db.add(TimetableEntry(
                building_id=b_a.id, floor_id=f_a3.id, room_id=r302.id,
                subject="CS402 - Smart Energy Systems (Class Cancelled)", faculty_name="Prof. Anitha Devi",
                schedule_date=today_str, start_time="08:00", end_time="23:59", status="Free"
            ))

            # Seed default SMS recipient if mobile set in env
            default_mobile = os.getenv("SHADOW_DEFAULT_ALERT_MOBILE", "").strip()
            if default_mobile:
                db.add(SmsRecipient(
                    name="Campus Energy Coordinator",
                    role="Primary Demo Mobile",
                    mobile_number=default_mobile,
                    building_scope="ALL",
                    is_active=True,
                ))

            db.add(
                ActivityLog(
                    actor_username="system",
                    action_type="DB_SEED",
                    target_entity="CampusHierarchy",
                    detail="Seeded Blocks A/B/C, Floor 3, Room 302 demonstration scenario (2.4 kW / 8 devices / 0.72 kWh est. waste).",
                    level="INFO",
                )
            )


def get_setting(key: str, default: str = "") -> str:
    try:
        with get_session() as db:
            row = db.get(SystemSetting, key)
            return row.value if row else default
    except Exception:
        return default


def set_setting(key: str, value: str, actor: str = "admin") -> None:
    with get_session() as db:
        row = db.get(SystemSetting, key)
        if row:
            row.value = str(value)
        else:
            db.add(SystemSetting(key=key, value=str(value)))
        db.add(ActivityLog(actor_username=actor, action_type="SETTING_UPDATE", target_entity=key, detail=f"Updated {key}={value}"))


def log_activity(actor: str, action_type: str, target: str, detail: str, level: str = "INFO") -> None:
    with get_session() as db:
        db.add(ActivityLog(actor_username=actor, action_type=action_type, target_entity=target, detail=detail, level=level))


def get_room_estimated_load(db, room_id: int) -> tuple[float, float, int]:
    """Returns (total_watts, total_kw, total_device_quantity) for active devices in a room."""
    devices = db.query(ElectricalDevice).filter_by(room_id=room_id, is_active=True).all()
    total_w = sum((d.quantity or 0) * (d.estimated_wattage_w or 0.0) for d in devices)
    total_qty = sum((d.quantity or 0) for d in devices)
    return round(total_w, 2), round(total_w / 1000.0, 3), int(total_qty)


def create_db_backup() -> str:
    """Copies SQLite database to backups/ with timestamp and returns backup path."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = BACKUPS_DIR / f"shadow_campus_{ts}.db"
    if DB_PATH.exists():
        shutil.copy2(DB_PATH, dst)
    return str(dst)
