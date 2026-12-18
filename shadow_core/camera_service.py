"""
SHADOW - Non-Blocking Live Camera & YOLO Occupancy Service
Manages hardware USB/laptop webcams, RTSP streams, and demonstration video files
using a single-handle background worker thread so Streamlit UI never blocks and
never opens duplicate camera handles.
"""

from __future__ import annotations

import json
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
    DeviceDetectionEvent,
    OccupancyEvent,
    Room,
    get_session,
    get_setting,
)
from shadow_core.waste_engine_db import waste_detector


class LiveCameraManager:
    """Thread-safe singleton camera capture, reconnection & YOLO tracking pipeline."""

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

        self.connection_status: str = "DISCONNECTED"  # CONNECTED | DISCONNECTED | RECONNECTING | UNAVAILABLE | ERROR
        self.processing_status: str = "IDLE"          # IDLE | STREAMING | INFERRING | RECONNECTING | ERROR
        self.last_error: str = ""
        self.latest_raw_frame: Optional[np.ndarray] = None
        self.latest_annotated_frame: Optional[np.ndarray] = None
        self.latest_jpeg_bytes: Optional[bytes] = None
        self.latest_analysis: Optional[Dict[str, Any]] = None
        self.latest_waste_eval: Optional[Dict[str, Any]] = None
        self.last_detection_time: Optional[datetime] = None
        self.frames_captured: int = 0
        self.fps_capture: float = 0.0
        self.inference_latency_ms: float = 0.0
        self.reconnect_attempts: int = 0
        self.auto_trigger_sms: bool = False

        self._last_db_log_ts: float = 0.0
        self._conf_threshold: float = 0.40
        self._process_interval_s: float = 0.35

    def configure(
        self,
        room_number: str,
        camera_name: str,
        source_type: str,
        source_value: Any,
        conf_threshold: float = 0.40,
        process_interval_s: float = 0.35,
        auto_trigger_sms: bool = False,
    ) -> None:
        with self._lock:
            self.room_number = room_number
            self.camera_name = camera_name
            self.source_type = source_type
            self.source_value = source_value
            self._conf_threshold = float(conf_threshold)
            self._process_interval_s = max(0.15, float(process_interval_s))
            self.auto_trigger_sms = bool(auto_trigger_sms)
            self.is_real_camera = source_type in ("usb", "rtsp")
            self.is_demonstration = not self.is_real_camera

    def _open_capture(self) -> tuple[Optional[cv2.VideoCapture], str]:
        target = int(self.source_value) if self.source_type == "usb" else str(self.source_value)
        if self.source_type == "video_file" and not os.path.exists(str(target)):
            return None, f"Video file not found: {target}"

        cap = None
        if self.source_type == "usb" and hasattr(cv2, "CAP_DSHOW"):
            cap = cv2.VideoCapture(target, cv2.CAP_DSHOW)
        if not cap or not cap.isOpened():
            cap = cv2.VideoCapture(target)
        if not cap or not cap.isOpened():
            return None, f"Camera device '{target}' ({self.source_type}) unavailable or permission denied."

        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            if self.source_type == "usb":
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                cap.set(cv2.CAP_PROP_FPS, 30)
        except Exception:
            pass
        return cap, ""

    def start(self) -> tuple[bool, str]:
        """Opens exactly one capture handle and launches non-blocking worker thread."""
        self.stop()
        self._stop_event.clear()
        self.last_error = ""
        self.reconnect_attempts = 0
        ai_engine.reset_room(self.room_number)

        if self.source_type == "synthetic":
            with self._lock:
                self.connection_status = "CONNECTED"
                self.processing_status = "STREAMING"
                self.is_running = True
                self.is_real_camera = False
                self.is_demonstration = True
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
            self._update_db_camera("CONNECTED", "")
            return True, "Demonstration synthetic camera stream started."

        try:
            cap, err = self._open_capture()
            if cap is None:
                self._mark_unavailable(err)
                return False, err

            ok, frame = cap.read()
            if not ok or frame is None:
                cap.release()
                msg = f"Camera '{self.source_value}' opened but returned no frames. Check OS camera permissions or other apps."
                self._mark_unavailable(msg)
                return False, msg

            with self._lock:
                self._cap = cap
                self.connection_status = "CONNECTED"
                self.processing_status = "STREAMING"
                self.is_running = True
                self.frames_captured = 1
                self.latest_raw_frame = frame.copy()

            self._process_frame(frame, force_db_log=True)

            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
            self._update_db_camera("CONNECTED", "")
            return True, f"Camera '{self.camera_name}' connected and streaming continuously ({frame.shape[1]}x{frame.shape[0]})."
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
            self.processing_status = "IDLE"
            if self.connection_status in ("CONNECTED", "RECONNECTING"):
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
                "processing_status": self.processing_status,
                "last_error": self.last_error,
                "annotated_frame": None if self.latest_annotated_frame is None else self.latest_annotated_frame.copy(),
                "jpeg_bytes": self.latest_jpeg_bytes,
                "analysis": dict(self.latest_analysis) if self.latest_analysis else None,
                "waste_eval": dict(self.latest_waste_eval) if self.latest_waste_eval else None,
                "last_detection_time": self.last_detection_time,
                "frames_captured": self.frames_captured,
                "fps_capture": self.fps_capture,
                "inference_latency_ms": self.inference_latency_ms,
                "reconnect_attempts": self.reconnect_attempts,
                "yolo_available": ai_engine.yolo_model is not None,
                "model_used": ai_engine.model_used,
            }

    def _mark_unavailable(self, reason: str, keep_running: bool = False) -> None:
        with self._lock:
            if not keep_running:
                self.is_running = False
            self.connection_status = "RECONNECTING" if keep_running else "UNAVAILABLE"
            self.processing_status = "RECONNECTING" if keep_running else "ERROR"
            self.last_error = reason
            if not keep_running:
                self.latest_raw_frame = None
                self.latest_annotated_frame = None
                self.latest_jpeg_bytes = None
        self._update_db_camera("RECONNECTING" if keep_running else "UNAVAILABLE", reason)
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

    def _attempt_reconnect(self) -> bool:
        """Attempts non-blocking camera recovery without dropping occupancy UNKNOWN safety."""
        with self._lock:
            if self._cap is not None:
                try:
                    self._cap.release()
                except Exception:
                    pass
                self._cap = None
            self.reconnect_attempts += 1
            self.connection_status = "RECONNECTING"
            self.processing_status = "RECONNECTING"

        cap, err = self._open_capture()
        if cap is None:
            self._mark_unavailable(err, keep_running=True)
            return False

        ok, frame = cap.read()
        if not ok or frame is None:
            cap.release()
            return False

        with self._lock:
            self._cap = cap
            self.connection_status = "CONNECTED"
            self.processing_status = "STREAMING"
            self.last_error = ""
            self.latest_raw_frame = frame
        self._update_db_camera("CONNECTED", "")
        return True

    def _run_loop(self) -> None:
        synth = None
        if self.source_type == "synthetic":
            synth = SyntheticClassroomSource(self.camera_name, self.room_number, str(self.source_value or "waste_scenario"))

        last_infer_ts = 0.0
        consecutive_failures = 0
        fps_win_start = time.time()
        fps_win_frames = 0

        while not self._stop_event.is_set():
            frame = None
            if synth is not None:
                ok, frame, _ = synth.read_frame()
                time.sleep(0.15)
            else:
                with self._lock:
                    cap = self._cap
                if cap is None or not cap.isOpened():
                    if not self._attempt_reconnect():
                        if self.reconnect_attempts >= 20:
                            self._mark_unavailable("Camera disconnected; max reconnection attempts reached.", keep_running=False)
                            break
                        self._stop_event.wait(1.5)
                    continue

                ok, frame = cap.read()
                if not ok or frame is None:
                    if self.source_type == "video_file":
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        ok, frame = cap.read()
                    else:
                        consecutive_failures += 1
                        if consecutive_failures >= 8:
                            self._mark_unavailable("Camera stream interrupted; attempting automatic reconnection...", keep_running=True)
                            consecutive_failures = 0
                            if not self._attempt_reconnect():
                                if self.reconnect_attempts >= 20:
                                    self._mark_unavailable("Camera disconnected during live stream.", keep_running=False)
                                    break
                                self._stop_event.wait(1.5)
                            continue
                        time.sleep(0.04)
                        continue
                else:
                    consecutive_failures = 0

            if frame is None:
                continue

            fps_win_frames += 1
            now_ts = time.time()
            elapsed_fps = now_ts - fps_win_start
            with self._lock:
                self.frames_captured += 1
                self.latest_raw_frame = frame
                if elapsed_fps >= 1.0:
                    self.fps_capture = round(fps_win_frames / elapsed_fps, 1)
                    fps_win_start = now_ts
                    fps_win_frames = 0

            if (now_ts - last_infer_ts) >= self._process_interval_s:
                last_infer_ts = now_ts
                self._process_frame(frame, force_db_log=False)

            time.sleep(0.02)

    def _process_frame(self, frame: np.ndarray, force_db_log: bool = False) -> None:
        with self._lock:
            self.processing_status = "INFERRING"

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
        ok_jpg, buf_jpg = cv2.imencode(".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        jpeg_bytes = buf_jpg.tobytes() if ok_jpg else None
        now_dt = datetime.now()

        with self._lock:
            self.latest_analysis = analysis
            self.latest_annotated_frame = annotated
            self.latest_jpeg_bytes = jpeg_bytes
            self.last_detection_time = now_dt
            self.inference_latency_ms = float(analysis.get("latency_ms", 0.0))
            self.processing_status = "STREAMING"
            if self.connection_status == "RECONNECTING":
                self.connection_status = "CONNECTED"

        # Persist OccupancyEvent + DeviceDetectionEvent + run WasteDetector at configured interval
        confirm_interval = max(2.0, float(get_setting("confirmation_interval_sec", "10")))
        if force_db_log or (time.time() - self._last_db_log_ts) >= confirm_interval:
            self._last_db_log_ts = time.time()
            p_cnt = int(analysis["people_count"])
            occ_status = "OCCUPIED" if p_cnt > 0 else "EMPTY"
            dev_sum = analysis.get("detected_devices_summary", {})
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
                                note=f"Latency: {analysis['latency_ms']} ms | Devices: {dev_sum.get('total_detected', 0)}",
                            )
                        )
                        db.add(
                            DeviceDetectionEvent(
                                room_id=room.id,
                                camera_id=cam.id if cam else None,
                                total_detected=int(dev_sum.get("total_detected", 0)),
                                counts_json=json.dumps(dev_sum.get("counts_by_category", {})),
                                state_json=json.dumps(dev_sum.get("state_counts", {})),
                                avg_confidence=float(dev_sum.get("avg_confidence", 0.0)),
                                model_used=str(analysis.get("model_used", ai_engine.model_used)),
                                is_demonstration=self.is_demonstration,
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
                    device_operating_summary=dev_sum,
                )
                with self._lock:
                    self.latest_waste_eval = waste_res
            except Exception as exc:
                with self._lock:
                    self.last_error = f"DB event logging warning: {exc}"


_CAMERA_MANAGER_SINGLETON = LiveCameraManager()


def get_camera_manager() -> LiveCameraManager:
    return _CAMERA_MANAGER_SINGLETON
