"""
SHADOW - Non-Blocking Live Camera & YOLO Occupancy Service
Manages hardware USB/laptop webcams, RTSP streams, and demonstration video files
using a single-handle background worker thread so Streamlit UI never blocks and
never opens duplicate camera handles.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime
from typing import Any, Dict, Optional

import cv2
import numpy as np

from camera_ai import ai_engine
from camera_sources import SyntheticClassroomSource
from shadow_core.database import (
    ActivityLog,
    Camera,
    OccupancyEvent,
    Room,
    get_session,
    get_setting,
)
from shadow_core.waste_engine_db import waste_detector


class LiveCameraManager:
    """Thread-safe singleton camera capture & YOLO inference pipeline."""

    def __init__(self):
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._cap: Optional[cv2.VideoCapture] = None

        self.is_running: bool = False
        self.room_number: str = "302"
        self.camera_name: str = "CAM-A302-LIVE"
        self.source_type: str = "usb"  # usb | rtsp | video_file | synthetic
        self.source_value: Any = 0
        self.is_real_camera: bool = True
        self.is_demonstration: bool = False

        self.connection_status: str = "DISCONNECTED"  # CONNECTED | DISCONNECTED | UNAVAILABLE | ERROR
        self.last_error: str = ""
        self.latest_raw_frame: Optional[np.ndarray] = None
        self.latest_annotated_frame: Optional[np.ndarray] = None
        self.latest_analysis: Optional[Dict[str, Any]] = None
        self.latest_waste_eval: Optional[Dict[str, Any]] = None
        self.last_detection_time: Optional[datetime] = None
        self.frames_captured: int = 0
        self.auto_trigger_sms: bool = False

        self._last_db_log_ts: float = 0.0
        self._conf_threshold: float = 0.40
        self._process_interval_s: float = 1.0

    def configure(
        self,
        room_number: str,
        camera_name: str,
        source_type: str,
        source_value: Any,
        conf_threshold: float = 0.40,
        process_interval_s: float = 1.0,
        auto_trigger_sms: bool = False,
    ) -> None:
        with self._lock:
            self.room_number = room_number
            self.camera_name = camera_name
            self.source_type = source_type
            self.source_value = source_value
            self._conf_threshold = float(conf_threshold)
            self._process_interval_s = max(0.3, float(process_interval_s))
            self.auto_trigger_sms = bool(auto_trigger_sms)
            self.is_real_camera = source_type in ("usb", "rtsp")
            self.is_demonstration = not self.is_real_camera

    def start(self) -> tuple[bool, str]:
        """Opens exactly one capture handle and launches non-blocking worker thread."""
        self.stop()
        self._stop_event.clear()
        self.last_error = ""

        if self.source_type == "synthetic":
            with self._lock:
                self.connection_status = "CONNECTED"
                self.is_running = True
                self.is_real_camera = False
                self.is_demonstration = True
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
            self._update_db_camera("CONNECTED", "")
            return True, "Demonstration synthetic camera stream started."

        try:
            target = int(self.source_value) if self.source_type == "usb" else str(self.source_value)
            if self.source_type == "video_file" and not os.path.exists(str(target)):
                msg = f"Video file not found: {target}"
                self._mark_unavailable(msg)
                return False, msg

            cap = cv2.VideoCapture(target)
            if not cap or not cap.isOpened():
                if self.source_type == "usb" and hasattr(cv2, "CAP_DSHOW"):
                    cap = cv2.VideoCapture(target, cv2.CAP_DSHOW)
            if not cap or not cap.isOpened():
                msg = (
                    f"Camera device '{target}' ({self.source_type}) is unavailable, "
                    "disconnected, or permission was denied."
                )
                self._mark_unavailable(msg)
                return False, msg

            # Grab one initial frame immediately to verify device read health
            ok, frame = cap.read()
            if not ok or frame is None:
                cap.release()
                msg = f"Camera '{target}' opened but returned no frames. Check OS camera permissions or other apps."
                self._mark_unavailable(msg)
                return False, msg

            with self._lock:
                self._cap = cap
                self.connection_status = "CONNECTED"
                self.is_running = True
                self.frames_captured = 0
                self.latest_raw_frame = frame.copy()

            # Run immediate first AI detection so UI has instant telemetry
            self._process_frame(frame, force_db_log=True)

            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
            self._update_db_camera("CONNECTED", "")
            return True, f"Camera '{self.camera_name}' connected and streaming ({frame.shape[1]}x{frame.shape[0]})."
        except Exception as exc:
            msg = f"Camera initialization error: {exc}"
            self._mark_unavailable(msg)
            return False, msg

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        with self._lock:
            if self._cap is not None:
                try:
                    self._cap.release()
                except Exception:
                    pass
                self._cap = None
            self.is_running = False
            if self.connection_status == "CONNECTED":
                self.connection_status = "DISCONNECTED"
        self._update_db_camera("DISCONNECTED", "")

    def capture_single_snapshot(self) -> tuple[bool, str]:
        """Captures and analyzes one frame safely (auto-opens temporarily only if stopped)."""
        if self.is_running and self.latest_raw_frame is not None:
            with self._lock:
                frame = self.latest_raw_frame.copy()
            self._process_frame(frame, force_db_log=True)
            return True, "Captured frame from active camera stream."

        ok, msg = self.start()
        if not ok:
            return False, msg
        time.sleep(0.2)
        self.stop()
        return True, "Single real frame captured and analyzed."

    def get_snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "is_running": self.is_running,
                "room_number": self.room_number,
                "camera_name": self.camera_name,
                "source_type": self.source_type,
                "is_real_camera": self.is_real_camera,
                "is_demonstration": self.is_demonstration,
                "connection_status": self.connection_status,
                "last_error": self.last_error,
                "annotated_frame": None if self.latest_annotated_frame is None else self.latest_annotated_frame.copy(),
                "analysis": dict(self.latest_analysis) if self.latest_analysis else None,
                "waste_eval": dict(self.latest_waste_eval) if self.latest_waste_eval else None,
                "last_detection_time": self.last_detection_time,
                "frames_captured": self.frames_captured,
                "yolo_available": ai_engine.yolo_model is not None,
                "model_used": ai_engine.model_used,
            }

    def _mark_unavailable(self, reason: str) -> None:
        with self._lock:
            self.is_running = False
            self.connection_status = "UNAVAILABLE"
            self.last_error = reason
            self.latest_raw_frame = None
            self.latest_annotated_frame = None
        self._update_db_camera("UNAVAILABLE", reason)
        # Critical Section 8 & 11 rule: Camera unavailable -> UNKNOWN, never EMPTY!
        waste_detector.evaluate_room(
            room_number=self.room_number,
            camera_connected=False,
            occupancy_count=None,
            trigger_sms=False,
        )

    def _update_db_camera(self, status: str, err: str) -> None:
        try:
            with get_session() as db:
                cam = db.query(Camera).filter_by(camera_name=self.camera_name).first()
                if cam:
                    cam.connection_status = status
                    cam.last_error = err[:500]
                    if status == "CONNECTED":
                        cam.last_frame_at = datetime.now()
        except Exception:
            pass

    def _run_loop(self) -> None:
        synth = None
        if self.source_type == "synthetic":
            synth = SyntheticClassroomSource(self.camera_name, self.room_number, str(self.source_value or "waste_scenario"))

        last_infer_ts = 0.0
        consecutive_failures = 0

        while not self._stop_event.is_set():
            frame = None
            if synth is not None:
                ok, frame, _ = synth.read_frame()
                time.sleep(0.25)
            else:
                with self._lock:
                    cap = self._cap
                if cap is None or not cap.isOpened():
                    self._mark_unavailable("Camera handle lost or disconnected.")
                    break
                ok, frame = cap.read()
                if not ok or frame is None:
                    if self.source_type == "video_file":
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        ok, frame = cap.read()
                    else:
                        consecutive_failures += 1
                        if consecutive_failures >= 10:
                            self._mark_unavailable("Camera disconnected during live stream (no frames received).")
                            break
                        time.sleep(0.1)
                        continue
                else:
                    consecutive_failures = 0

            if frame is None:
                continue

            with self._lock:
                self.frames_captured += 1
                self.latest_raw_frame = frame

            now_ts = time.time()
            if (now_ts - last_infer_ts) >= self._process_interval_s:
                last_infer_ts = now_ts
                self._process_frame(frame, force_db_log=False)

            time.sleep(0.05)

    def _process_frame(self, frame: np.ndarray, force_db_log: bool = False) -> None:
        force_scen = None
        if self.source_type == "synthetic":
            force_scen = str(self.source_value or "waste_scenario")
        elif self.source_type == "video_file":
            fname = str(self.source_value).lower()
            if "empty" in fname or "waste" in fname or "unattended" in fname:
                force_scen = "waste_scenario"
            elif "occupied" in fname or "lecture" in fname or "seminar" in fname:
                force_scen = "occupied_class"

        analysis = ai_engine.analyze_frame(
            frame=frame,
            room_id=self.room_number,
            force_scenario=force_scen,
            conf_threshold=self._conf_threshold,
            real_camera_mode=self.is_real_camera,
        )
        annotated = ai_engine.draw_annotations(frame, analysis)
        now_dt = datetime.now()

        with self._lock:
            self.latest_analysis = analysis
            self.latest_annotated_frame = annotated
            self.last_detection_time = now_dt

        # Persist OccupancyEvent + run WasteDetector at configured confirmation interval
        confirm_interval = max(2.0, float(get_setting("confirmation_interval_sec", "10")))
        if force_db_log or (time.time() - self._last_db_log_ts) >= confirm_interval:
            self._last_db_log_ts = time.time()
            p_cnt = int(analysis["people_count"])
            occ_status = "OCCUPIED" if p_cnt > 0 else "EMPTY"
            try:
                with get_session() as db:
                    room = db.query(Room).filter_by(room_number=self.room_number).first()
                    cam = db.query(Camera).filter_by(camera_name=self.camera_name).first()
                    if room:
                        db.add(
                            OccupancyEvent(
                                room_id=room.id,
                                camera_id=cam.id if cam else None,
                                detected_people_count=p_cnt,
                                occupancy_status=occ_status,
                                confidence=float(analysis["occupancy_confidence"]),
                                source_mode=("USB Webcam (Live)" if self.source_type == "usb" else self.source_type),
                                model_used=str(analysis.get("model_used", ai_engine.model_used)),
                                is_demonstration=self.is_demonstration,
                                note=f"Latency: {analysis['latency_ms']} ms",
                            )
                        )
                        if cam:
                            cam.last_frame_at = now_dt
                            cam.connection_status = "CONNECTED"
                waste_res = waste_detector.evaluate_room(
                    room_number=self.room_number,
                    camera_connected=True,
                    occupancy_count=p_cnt,
                    trigger_sms=self.auto_trigger_sms,
                    is_demonstration=self.is_demonstration,
                )
                with self._lock:
                    self.latest_waste_eval = waste_res
            except Exception as exc:
                with self._lock:
                    self.last_error = f"DB event logging warning: {exc}"


_CAMERA_MANAGER_SINGLETON = LiveCameraManager()


def get_camera_manager() -> LiveCameraManager:
    return _CAMERA_MANAGER_SINGLETON
