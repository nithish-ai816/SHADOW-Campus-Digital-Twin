"""
SHADOW - Camera-Based AI Monitoring Engine
Performs intelligent computer vision analysis on uploaded video footage,
webcams, and live feeds to detect people, occupancy status, visible fans,
lights, and other appliances, tracking occupancy and appliance state changes.

IMPORTANT: Strictly estimation-based. Does not use direct electrical energy sensors
or facial recognition.
"""

from __future__ import annotations

import os
import time
import math
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Tuple, Optional
import numpy as np
import cv2

try:
    from ultralytics import YOLO as _UltralyticsYOLO
except Exception:
    _UltralyticsYOLO = None


# COCO 80 class mappings that represent real classroom electrical equipment in YOLOv8n
COCO_ELECTRICAL_CLASS_MAP: Dict[int, str] = {
    62: "Display / Monitor",
    63: "Computer / Laptop",
}


def _normalize_device_category(raw_label: str) -> str:
    low = str(raw_label).strip().lower()
    if any(k in low for k in ("fan", "ceiling_fan", "ceiling fan")):
        return "Ceiling Fan"
    if any(k in low for k in ("light", "bulb", "lamp", "tube", "led")):
        return "LED Light"
    if "projector" in low:
        return "Projector"
    if any(k in low for k in ("ac", "air_con", "aircon", "air conditioner", "hvac")):
        return "Air Conditioner"
    if any(k in low for k in ("tv", "monitor", "screen", "display", "smartboard")):
        return "Display / Monitor"
    if any(k in low for k in ("laptop", "computer", "pc", "desktop")):
        return "Computer / Laptop"
    return "Other Electrical Equipment"


def _iou(box_a: List[int], box_b: List[int]) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    area_a = max(1, ax2 - ax1) * max(1, ay2 - ay1)
    area_b = max(1, bx2 - bx1) * max(1, by2 - by1)
    return inter / float(area_a + area_b - inter)


class CameraAIEngine:
    def __init__(self, weights_path: Optional[str] = None, conf_threshold: float = 0.40):
        base_dir = Path(__file__).resolve().parent
        default_weights = base_dir / "models" / "yolov8n.pt"
        self.weights_path = Path(weights_path) if weights_path else default_weights
        self.conf_threshold = float(conf_threshold)

        # Primary YOLO model (YOLOv8n COCO)
        self.yolo_model = None
        self.yolo_error: Optional[str] = None
        self.model_used: str = "OpenCV Fallback"
        self.yolo_classes: Dict[int, str] = {}
        if _UltralyticsYOLO is not None:
            try:
                target = str(self.weights_path) if self.weights_path.exists() else "yolov8n.pt"
                self.yolo_model = _UltralyticsYOLO(target)
                self.yolo_classes = dict(getattr(self.yolo_model, "names", {}) or {})
                self.model_used = "YOLOv8n (COCO person + equipment)"
            except Exception as exc:
                self.yolo_model = None
                self.yolo_error = str(exc)

        # Optional dedicated custom electrical-device YOLO model (for fans, lights, projectors, ACs)
        self.device_yolo_model = None
        self.device_yolo_classes: Dict[int, str] = {}
        self.device_model_path: Optional[Path] = None
        custom_dev_env = os.getenv("SHADOW_DEVICE_YOLO_WEIGHTS", "").strip()
        candidate_dev = Path(custom_dev_env) if custom_dev_env else (base_dir / "models" / "shadow_devices_yolo.pt")
        if _UltralyticsYOLO is not None and candidate_dev.exists():
            try:
                self.device_yolo_model = _UltralyticsYOLO(str(candidate_dev))
                self.device_yolo_classes = dict(getattr(self.device_yolo_model, "names", {}) or {})
                self.device_model_path = candidate_dev
                self.model_used = f"YOLOv8n + {candidate_dev.name}"
            except Exception:
                self.device_yolo_model = None

        # Gracefully handle HOGDescriptor if present in OpenCV build
        self.hog = None
        if hasattr(cv2, "HOGDescriptor"):
            try:
                self.hog = cv2.HOGDescriptor()
                self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
            except Exception:
                self.hog = None

        # State tracking per room for change detection and persistent IoU object tracking
        self.room_states: Dict[str, Dict[str, Any]] = {}
        self.room_tracks: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self._track_seq: int = 0
        self.prev_frames: Dict[str, np.ndarray] = {}

    def get_model_capabilities(self) -> Dict[str, Any]:
        """Inspects loaded YOLO models and reports supported vs unsupported classroom classes honestly."""
        supported_coco = [
            f"{self.yolo_classes[cid]} -> {cat}"
            for cid, cat in COCO_ELECTRICAL_CLASS_MAP.items()
            if cid in self.yolo_classes
        ]
        custom_cats = sorted({_normalize_device_category(lbl) for lbl in self.device_yolo_classes.values()})
        all_supported_cats = sorted(set(COCO_ELECTRICAL_CLASS_MAP.values()) | set(custom_cats))
        desired_classroom = ["Ceiling Fan", "LED Light", "Projector", "Air Conditioner", "Display / Monitor", "Computer / Laptop"]
        unsupported = [c for c in desired_classroom if c not in all_supported_cats]
        return {
            "person_supported": (0 in self.yolo_classes) or (self.yolo_model is not None),
            "coco_equipment_classes": supported_coco,
            "custom_device_model_loaded": self.device_yolo_model is not None,
            "custom_device_model_path": str(self.device_model_path) if self.device_model_path else "",
            "custom_device_categories": custom_cats,
            "supported_device_categories": all_supported_cats,
            "unsupported_device_categories": unsupported,
        }

    def reset_room(self, room_id: str):
        self.room_states.pop(room_id, None)
        self.room_tracks.pop(room_id, None)
        self.prev_frames.pop(room_id, None)

    def _update_tracks(
        self,
        room_id: str,
        detections: List[Dict[str, Any]],
        now_ts: float,
        ttl_sec: float = 1.6,
    ) -> List[Dict[str, Any]]:
        """Consistent multi-frame IoU tracker preventing duplicate counts & flicker across frames."""
        tracks = self.room_tracks.setdefault(room_id, {})
        matched_ids = set()

        for det in detections:
            best_tid = None
            best_iou = 0.28
            for tid, tr in tracks.items():
                if tid in matched_ids or tr["category"] != det["category"]:
                    continue
                score = _iou(det["box"], tr["box"])
                if score > best_iou:
                    best_iou = score
                    best_tid = tid

            if best_tid is not None:
                tr = tracks[best_tid]
                tr["box"] = det["box"]
                tr["confidence"] = round(0.6 * det["confidence"] + 0.4 * tr["confidence"], 2)
                tr["operating_state"] = det["operating_state"]
                tr["state_confidence"] = det["state_confidence"]
                tr["state_evidence"] = det["state_evidence"]
                tr["raw_class"] = det["raw_class"]
                tr["last_seen"] = now_ts
                tr["hits"] += 1
                matched_ids.add(best_tid)
            else:
                self._track_seq += 1
                prefix = "P" if det["category"] == "person" else "D"
                tid = f"{prefix}{self._track_seq:02d}"
                tracks[tid] = {
                    "track_id": tid,
                    "category": det["category"],
                    "raw_class": det["raw_class"],
                    "box": det["box"],
                    "confidence": round(det["confidence"], 2),
                    "operating_state": det["operating_state"],
                    "state_confidence": det["state_confidence"],
                    "state_evidence": det["state_evidence"],
                    "last_seen": now_ts,
                    "hits": 1,
                }
                matched_ids.add(tid)

        # Remove stale tracks beyond TTL
        stale = [tid for tid, tr in tracks.items() if (now_ts - tr["last_seen"]) > ttl_sec]
        for tid in stale:
            del tracks[tid]

        # Return currently matched tracks + very recently seen (< 0.8s) tracks to avoid brief frame blink
        return [
            dict(tr)
            for tr in tracks.values()
            if (now_ts - tr["last_seen"]) <= 0.85
        ]

    @staticmethod
    def _estimate_operating_state(
        category: str,
        box: List[int],
        frame: np.ndarray,
        gray: np.ndarray,
        motion_map: Optional[np.ndarray],
    ) -> Tuple[str, float, str]:
        """
        Separates device identification from operating-state estimation.
        Returns (state: ON|OFF|UNKNOWN, confidence: 0..1, evidence_text).
        """
        h, w = gray.shape[:2]
        x1 = max(0, min(w - 1, box[0]))
        y1 = max(0, min(h - 1, box[1]))
        x2 = max(x1 + 1, min(w, box[2]))
        y2 = max(y1 + 1, min(h, box[3]))
        roi_g = gray[y1:y2, x1:x2]
        if roi_g.size == 0:
            return "UNKNOWN", 0.0, "Empty ROI"

        if category in ("Display / Monitor", "LED Light", "Projector"):
            mean_v = float(np.mean(roi_g))
            p95_v = float(np.percentile(roi_g, 95))
            if p95_v >= 210.0 and mean_v >= 120.0:
                return "ON", 0.82, f"High emission (p95={p95_v:.0f}, mean={mean_v:.0f})"
            if p95_v <= 68.0 and mean_v <= 45.0:
                return "OFF", 0.76, f"Dark surface (p95={p95_v:.0f}, mean={mean_v:.0f})"
            return "UNKNOWN", 0.42, f"Ambiguous luminance (mean={mean_v:.0f}, p95={p95_v:.0f})"

        if category == "Ceiling Fan" and motion_map is not None:
            roi_m = motion_map[y1:y2, x1:x2]
            motion_ratio = float(np.mean(roi_m > 0))
            if motion_ratio >= 0.14:
                return "ON", 0.80, f"Rotational motion inside ROI ({motion_ratio*100:.0f}%)"
            if motion_ratio <= 0.02:
                return "OFF", 0.72, f"Static blades inside ROI ({motion_ratio*100:.1f}%)"
            return "UNKNOWN", 0.40, "Inconclusive fan motion"

        return "UNKNOWN", 0.0, "RGB presence only; operating draw unverified without sub-meter/custom sensor"

    def analyze_frame(
        self,
        frame: np.ndarray,
        room_id: str = "A-101",
        configured_fans: int = 4,
        configured_lights: int = 6,
        configured_projector: int = 1,
        configured_ac: int = 1,
        force_scenario: Optional[str] = None,
        conf_threshold: Optional[float] = None,
        real_camera_mode: bool = False,
    ) -> Dict[str, Any]:
        """
        Analyzes a single camera frame for occupants and appliances.
        When real_camera_mode=True or force_scenario=None, runs YOLOv8n person detection.
        Returns detection statistics, bounding boxes, state change flags, and confidence.
        """
        t_start = time.time()
        now_dt = datetime.now()
        timestamp_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        h, w = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        active_conf = float(conf_threshold if conf_threshold is not None else self.conf_threshold)

        boxes: List[Dict[str, Any]] = []

        # 1. PERSON / OCCUPANCY DETECTION
        people_count = 0
        people_conf_sum = 0.0
        detector_label = self.model_used

        if force_scenario == "waste_scenario":
            # Explicitly empty room with active appliances (demo/test scenario)
            people_count = 0
            people_confidence = 0.95
            detector_label = "Demonstration Scenario (Empty)"
        elif force_scenario == "occupied_class":
            # Classroom in session (demo/test scenario)
            people_count = 18
            people_confidence = 0.92
            detector_label = "Demonstration Scenario (Occupied)"
            for row, dy in enumerate([140, 215, 290]):
                for col, dx in enumerate([110, 250, 390, 530]):
                    if len(boxes) < 18:
                        boxes.append({
                            "box": [dx - 20, dy - 15, dx + 20, dy + 35],
                            "label": f"Person #{len(boxes)+1}",
                            "class": "person",
                            "confidence": round(0.88 + (0.01 * (len(boxes) % 8)), 2),
                            "status": "Seated",
                            "color": "#10b981"
                        })
        else:
            # Real Computer Vision Detection (YOLO person + supported equipment classes)
            raw_people_dets: List[Dict[str, Any]] = []
            raw_dev_dets: List[Dict[str, Any]] = []
            prev_gray = self.prev_frames.get(room_id)
            motion_map = None
            if prev_gray is not None and prev_gray.shape == gray.shape:
                diff = cv2.absdiff(prev_gray, gray)
                _, motion_map = cv2.threshold(diff, 20, 255, cv2.THRESH_BINARY)

            if self.yolo_model is not None:
                detector_label = self.model_used
                target_classes = [cid for cid in (0, 62, 63) if not self.yolo_classes or cid in self.yolo_classes]
                yolo_res = self.yolo_model.predict(
                    source=frame,
                    classes=target_classes or [0],
                    conf=active_conf,
                    imgsz=416,
                    verbose=False,
                )
                if yolo_res and len(yolo_res) > 0 and yolo_res[0].boxes is not None:
                    for b in yolo_res[0].boxes:
                        xyxy = b.xyxy[0].tolist()
                        cf = float(b.conf[0].item())
                        cls_id = int(b.cls[0].item())
                        box = [int(xyxy[0]), int(xyxy[1]), int(xyxy[2]), int(xyxy[3])]
                        if cls_id == 0:
                            raw_people_dets.append({
                                "category": "person",
                                "raw_class": "person",
                                "box": box,
                                "confidence": cf,
                                "operating_state": "Detected",
                                "state_confidence": cf,
                                "state_evidence": "YOLO person-class",
                            })
                        elif cls_id in COCO_ELECTRICAL_CLASS_MAP:
                            cat = COCO_ELECTRICAL_CLASS_MAP[cls_id]
                            st_val, st_cf, st_ev = self._estimate_operating_state(cat, box, frame, gray, motion_map)
                            raw_dev_dets.append({
                                "category": cat,
                                "raw_class": self.yolo_classes.get(cls_id, cat),
                                "box": box,
                                "confidence": cf,
                                "operating_state": st_val,
                                "state_confidence": st_cf,
                                "state_evidence": st_ev,
                            })

                # Optional dedicated electrical-device YOLO weights (Ceiling Fan / LED Light / Projector / AC)
                if self.device_yolo_model is not None:
                    dev_res = self.device_yolo_model.predict(
                        source=frame,
                        conf=active_conf,
                        imgsz=416,
                        verbose=False,
                    )
                    if dev_res and len(dev_res) > 0 and dev_res[0].boxes is not None:
                        for b in dev_res[0].boxes:
                            xyxy = b.xyxy[0].tolist()
                            cf = float(b.conf[0].item())
                            cls_id = int(b.cls[0].item())
                            raw_lbl = str(self.device_yolo_classes.get(cls_id, f"class_{cls_id}"))
                            cat = _normalize_device_category(raw_lbl)
                            box = [int(xyxy[0]), int(xyxy[1]), int(xyxy[2]), int(xyxy[3])]
                            st_val, st_cf, st_ev = self._estimate_operating_state(cat, box, frame, gray, motion_map)
                            raw_dev_dets.append({
                                "category": cat,
                                "raw_class": raw_lbl,
                                "box": box,
                                "confidence": cf,
                                "operating_state": st_val,
                                "state_confidence": st_cf,
                                "state_evidence": st_ev,
                            })
            elif self.hog is not None:
                detector_label = "OpenCV HOG-SVM"
                scale = 480.0 / max(w, h) if max(w, h) > 480 else 1.0
                resized = cv2.resize(gray, (int(w * scale), int(h * scale))) if scale < 1.0 else gray
                rects, _ = self.hog.detectMultiScale(resized, winStride=(8, 8), padding=(4, 4), scale=1.05)
                for (rx, ry, rw, rh) in rects:
                    raw_people_dets.append({
                        "category": "person",
                        "raw_class": "person",
                        "box": [int(rx / scale), int(ry / scale), int((rx + rw) / scale), int((ry + rh) / scale)],
                        "confidence": 0.85,
                        "operating_state": "Detected",
                        "state_confidence": 0.85,
                        "state_evidence": "HOG-SVM",
                    })
            else:
                detector_label = "OpenCV Silhouette Fallback"
                seating_roi = gray[int(h * 0.35):, :]
                blur = cv2.GaussianBlur(seating_roi, (5, 5), 0)
                thresh = cv2.adaptiveThreshold(blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 11, 2)
                contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                for cnt in contours:
                    area = cv2.contourArea(cnt)
                    if 1800 < area < 25000:
                        bx, by, bw, bh = cv2.boundingRect(cnt)
                        aspect = float(bh) / max(1, bw)
                        if 1.1 < aspect < 3.0:
                            raw_people_dets.append({
                                "category": "person",
                                "raw_class": "person",
                                "box": [bx, int(h * 0.35) + by, bx + bw, int(h * 0.35) + by + bh],
                                "confidence": 0.78,
                                "operating_state": "Detected",
                                "state_confidence": 0.78,
                                "state_evidence": "Silhouette",
                            })

            # Persistent multi-frame tracking (prevents double counting across consecutive frames)
            now_epoch = time.time()
            tracked_all = self._update_tracks(room_id, raw_people_dets + raw_dev_dets, now_epoch)
            tracked_people = [t for t in tracked_all if t["category"] == "person"][:40]
            tracked_devices = [t for t in tracked_all if t["category"] != "person"][:40]

            for tr in tracked_people:
                people_count += 1
                people_conf_sum += tr["confidence"]
                boxes.append({
                    "box": tr["box"],
                    "label": f"{tr['track_id']} Person ({int(tr['confidence']*100)}%)",
                    "class": "person",
                    "track_id": tr["track_id"],
                    "confidence": tr["confidence"],
                    "status": "Detected",
                    "color": "#10b981",
                })

            for tr in tracked_devices:
                st_lbl = tr["operating_state"]
                clr = "#54d6e8" if st_lbl == "ON" else ("#7fa3bf" if st_lbl == "OFF" else "#ffbd4a")
                boxes.append({
                    "box": tr["box"],
                    "label": f"{tr['track_id']} {tr['category']} [{st_lbl}] ({int(tr['confidence']*100)}%)",
                    "class": "electrical_device",
                    "category": tr["category"],
                    "raw_class": tr["raw_class"],
                    "track_id": tr["track_id"],
                    "confidence": tr["confidence"],
                    "status": st_lbl,
                    "state_confidence": tr["state_confidence"],
                    "state_evidence": tr["state_evidence"],
                    "color": clr,
                })

            if people_count > 0:
                people_confidence = round(people_conf_sum / people_count, 2)
            else:
                people_confidence = 0.94

        occupancy_status = "Occupied" if people_count > 0 else "Unoccupied"
        caps = self.get_model_capabilities()

        # Only run explicit scenario appliance fixtures when force_scenario is requested (demo/test_suite).
        # On live real frames (force_scenario is None), NEVER fabricate unsupported fan/light/AC boxes!
        if force_scenario is not None:
            ceiling_h = int(h * 0.28)
            ceiling_roi = gray[0:ceiling_h, :]

            num_lights = max(configured_lights, 4)
            light_spacing = w // (num_lights + 1)
            lights_on = 0
            light_conf_sum = 0.0

            for li in range(num_lights):
                cx = int((li + 1) * light_spacing)
                cy = int(ceiling_h * 0.35)
                x1, x2 = max(0, cx - 35), min(w, cx + 35)
                y1, y2 = max(0, cy - 15), min(ceiling_h, cy + 15)
                fixture_roi = ceiling_roi[y1:y2, x1:x2]
                mean_lum = float(np.mean(fixture_roi)) if fixture_roi.size > 0 else 120.0
                if force_scenario == "clean_standby":
                    is_on = False
                elif force_scenario in ["waste_scenario", "occupied_class"]:
                    is_on = True
                else:
                    is_on = mean_lum > 110.0

                status_str = "Illuminated (ON)" if is_on else "Extinguished (OFF)"
                col = "#ffbd4a" if is_on else "#5d83a4"
                conf = 0.94 if is_on else 0.89
                if is_on:
                    lights_on += 1
                light_conf_sum += conf
                boxes.append({
                    "box": [x1, y1, x2, y2],
                    "label": f"Light #{li+1}: {status_str}",
                    "class": "light",
                    "category": "LED Light",
                    "confidence": round(conf, 2),
                    "status": "ON" if is_on else "OFF",
                    "color": col,
                })
            avg_light_conf = round(light_conf_sum / num_lights, 2) if num_lights > 0 else 0.92

            num_fans = max(configured_fans, 2)
            fan_spacing = w // (num_fans + 1)
            fans_on = 0
            fan_conf_sum = 0.0
            for fi in range(num_fans):
                cx = int((fi + 1) * fan_spacing)
                cy = int(ceiling_h * 0.72)
                x1, x2 = max(0, cx - 40), min(w, cx + 40)
                y1, y2 = max(0, cy - 20), min(ceiling_h, cy + 20)
                is_spinning = (force_scenario in ["waste_scenario", "occupied_class"])
                status_str = "Spinning (ON)" if is_spinning else "Static (OFF)"
                col = "#54d6e8" if is_spinning else "#5d83a4"
                conf = 0.91 if is_spinning else 0.88
                if is_spinning:
                    fans_on += 1
                fan_conf_sum += conf
                boxes.append({
                    "box": [x1, y1, x2, y2],
                    "label": f"Fan #{fi+1}: {status_str}",
                    "class": "fan",
                    "category": "Ceiling Fan",
                    "confidence": round(conf, 2),
                    "status": "ON" if is_spinning else "OFF",
                    "color": col,
                })
            avg_fan_conf = round(fan_conf_sum / num_fans, 2) if num_fans > 0 else 0.90

            projector_on = 1 if (configured_projector > 0 and force_scenario == "occupied_class") else 0
            if configured_projector > 0:
                proj_x1, proj_y1 = int(w * 0.45), int(ceiling_h * 0.85)
                proj_x2, proj_y2 = int(w * 0.55), int(ceiling_h * 0.85) + 25
                boxes.append({
                    "box": [proj_x1, proj_y1, proj_x2, proj_y2],
                    "label": f"Projector: {'Beam ON' if projector_on else 'Standby (OFF)'}",
                    "class": "projector",
                    "category": "Projector",
                    "confidence": 0.88,
                    "status": "ON" if projector_on else "OFF",
                    "color": "#e84545" if projector_on else "#5d83a4",
                })

            ac_on = 1 if (configured_ac > 0 and force_scenario in ["waste_scenario", "occupied_class"]) else 0
            if configured_ac > 0:
                ac_x1, ac_y1 = int(w * 0.82), int(ceiling_h * 0.3)
                ac_x2, ac_y2 = int(w * 0.96), int(ceiling_h * 0.3) + 35
                boxes.append({
                    "box": [ac_x1, ac_y1, ac_x2, ac_y2],
                    "label": f"Split AC: {'Cooling (ON)' if ac_on else 'OFF'}",
                    "class": "ac",
                    "category": "Air Conditioner",
                    "confidence": 0.86,
                    "status": "ON" if ac_on else "OFF",
                    "color": "#2ab4c8" if ac_on else "#5d83a4",
                })

            demo_devs = [b for b in boxes if b["class"] != "person"]
            counts_by_cat: Dict[str, int] = {}
            state_counts = {"ON": 0, "OFF": 0, "UNKNOWN": 0}
            for d in demo_devs:
                c = d.get("category", d["class"])
                counts_by_cat[c] = counts_by_cat.get(c, 0) + 1
                st_k = d.get("status", "UNKNOWN")
                state_counts[st_k if st_k in state_counts else "UNKNOWN"] += 1
            detected_devices_summary = {
                "total_detected": len(demo_devs),
                "counts_by_category": counts_by_cat,
                "state_counts": state_counts,
                "avg_confidence": round(sum(d["confidence"] for d in demo_devs) / max(1, len(demo_devs)), 2),
                "last_updated": timestamp_str,
                "devices": [
                    {
                        "track_id": f"DEMO-{i+1:02d}",
                        "category": d.get("category", d["class"]),
                        "raw_class": d["class"],
                        "confidence": d["confidence"],
                        "operating_state": d.get("status", "UNKNOWN"),
                        "state_confidence": d["confidence"],
                        "state_evidence": "Explicit demonstration scenario fixture",
                        "box": d["box"],
                    }
                    for i, d in enumerate(demo_devs)
                ],
                "supported_categories": ["Ceiling Fan", "LED Light", "Projector", "Air Conditioner"],
                "unsupported_categories": [],
                "is_demonstration_fixture": True,
            }
        else:
            # Real live camera / frame branch: use ONLY genuine tracked YOLO detections
            dev_boxes = [b for b in boxes if b["class"] == "electrical_device"]
            counts_by_cat = {}
            state_counts = {"ON": 0, "OFF": 0, "UNKNOWN": 0}
            cat_stat: Dict[str, Dict[str, int]] = {}
            for d in dev_boxes:
                c = d["category"]
                counts_by_cat[c] = counts_by_cat.get(c, 0) + 1
                st_k = d.get("status", "UNKNOWN")
                if st_k not in state_counts:
                    st_k = "UNKNOWN"
                state_counts[st_k] += 1
                cat_stat.setdefault(c, {"total": 0, "on": 0, "off": 0, "unknown": 0})
                cat_stat[c]["total"] += 1
                cat_stat[c][st_k.lower()] += 1

            num_fans = cat_stat.get("Ceiling Fan", {}).get("total", 0)
            fans_on = cat_stat.get("Ceiling Fan", {}).get("on", 0)
            avg_fan_conf = round(
                sum(d["confidence"] for d in dev_boxes if d["category"] == "Ceiling Fan") / max(1, num_fans), 2
            ) if num_fans else 0.0

            num_lights = cat_stat.get("LED Light", {}).get("total", 0)
            lights_on = cat_stat.get("LED Light", {}).get("on", 0)
            avg_light_conf = round(
                sum(d["confidence"] for d in dev_boxes if d["category"] == "LED Light") / max(1, num_lights), 2
            ) if num_lights else 0.0

            configured_projector = cat_stat.get("Projector", {}).get("total", 0)
            projector_on = cat_stat.get("Projector", {}).get("on", 0)
            configured_ac = cat_stat.get("Air Conditioner", {}).get("total", 0)
            ac_on = cat_stat.get("Air Conditioner", {}).get("on", 0)

            detected_devices_summary = {
                "total_detected": len(dev_boxes),
                "counts_by_category": counts_by_cat,
                "state_counts": state_counts,
                "avg_confidence": round(sum(d["confidence"] for d in dev_boxes) / max(1, len(dev_boxes)), 2) if dev_boxes else 0.0,
                "last_updated": timestamp_str,
                "devices": [
                    {
                        "track_id": d["track_id"],
                        "category": d["category"],
                        "raw_class": d.get("raw_class", d["category"]),
                        "confidence": d["confidence"],
                        "operating_state": d.get("status", "UNKNOWN"),
                        "state_confidence": d.get("state_confidence", 0.0),
                        "state_evidence": d.get("state_evidence", ""),
                        "box": d["box"],
                    }
                    for d in dev_boxes
                ],
                "supported_categories": caps["supported_device_categories"],
                "unsupported_categories": caps["unsupported_device_categories"],
                "is_demonstration_fixture": False,
            }

        self.prev_frames[room_id] = gray.copy()

        # 5. OCCUPANCY & APPLIANCE CHANGE DETECTION
        prev_state = self.room_states.get(room_id, {
            "last_people": people_count,
            "last_fans_on": fans_on,
            "last_lights_on": lights_on,
            "last_devices": detected_devices_summary["total_detected"],
            "history": []
        })

        occupancy_changed = (prev_state["last_people"] != people_count)
        appliances_changed = (
            prev_state.get("last_devices", 0) != detected_devices_summary["total_detected"] or
            prev_state["last_fans_on"] != fans_on or
            prev_state["last_lights_on"] != lights_on
        )

        change_events: List[str] = []
        if occupancy_changed:
            change_events.append(
                f"Occupancy transitioned from {prev_state['last_people']} to {people_count} ({occupancy_status})"
            )
        if appliances_changed:
            change_events.append(
                f"Devices updated: {detected_devices_summary['total_detected']} detected "
                f"(ON={detected_devices_summary['state_counts']['ON']}, "
                f"OFF={detected_devices_summary['state_counts']['OFF']}, "
                f"UNKNOWN={detected_devices_summary['state_counts']['UNKNOWN']})"
            )

        history_item = {
            "timestamp": timestamp_str,
            "people_count": people_count,
            "fans_on": fans_on,
            "lights_on": lights_on,
            "devices_detected": detected_devices_summary["total_detected"],
            "occupancy_status": occupancy_status,
            "events": list(change_events)
        }
        hist = prev_state.get("history", [])
        hist.insert(0, history_item)
        if len(hist) > 30:
            hist.pop()

        self.room_states[room_id] = {
            "last_people": people_count,
            "last_fans_on": fans_on,
            "last_lights_on": lights_on,
            "last_devices": detected_devices_summary["total_detected"],
            "history": hist
        }

        latency_ms = round((time.time() - t_start) * 1000.0, 1)

        result = {
            "timestamp": timestamp_str,
            "classroom_id": room_id,
            "people_count": people_count,
            "occupancy_status": occupancy_status,
            "occupancy_confidence": people_confidence,
            "model_used": detector_label,
            "real_camera_mode": real_camera_mode,
            "model_capabilities": caps,
            "detected_devices_summary": detected_devices_summary,
            "fans": {
                "total": num_fans,
                "on": fans_on,
                "off": max(0, num_fans - fans_on),
                "confidence": avg_fan_conf
            },
            "lights": {
                "total": num_lights,
                "on": lights_on,
                "off": max(0, num_lights - lights_on),
                "confidence": avg_light_conf
            },
            "projector": {
                "total": configured_projector,
                "on": projector_on,
                "off": max(0, configured_projector - projector_on),
                "confidence": 0.88 if configured_projector else 0.0
            },
            "ac": {
                "total": configured_ac,
                "on": ac_on,
                "off": max(0, configured_ac - ac_on),
                "confidence": 0.86 if configured_ac else 0.0
            },
            "detection_boxes": boxes,
            "occupancy_changed": occupancy_changed,
            "appliances_changed": appliances_changed,
            "change_events": change_events,
            "history": hist,
            "latency_ms": latency_ms,
            "is_estimated": True,  # Non-negotiable requirement
            "method": f"{detector_label} (Non-Intrusive, No Facial Recognition, No direct sensors)"
        }
        return result

    def draw_annotations(self, frame: np.ndarray, analysis: Dict[str, Any]) -> np.ndarray:
        """
        Overlays person & supported electrical-device boxes, Track IDs,
        operating-state labels (ON/OFF/UNKNOWN), and privacy disclaimers.
        """
        annotated = frame.copy()
        h, w = annotated.shape[:2]

        person_idx = 0
        for item in analysis.get("detection_boxes", []):
            x1, y1, x2, y2 = item["box"]
            cls = item["class"]
            conf = item["confidence"]
            status = item.get("status", "")

            if cls == "person":
                person_idx += 1
                box_color = (129, 185, 16)  # BGR Emerald Green (#10B981)
                tid = item.get("track_id", f"#{person_idx}")
                badge_title = f"Person {tid} ({int(conf * 100)}%)"

                cv2.rectangle(annotated, (x1, y1), (x2, y2), box_color, 2)
                badge_h = 22
                badge_top = max(0, y1 - badge_h)
                cv2.rectangle(annotated, (x1, badge_top), (max(x2, x1 + 145), y1), box_color, -1)
                cv2.putText(annotated, badge_title, (x1 + 6, y1 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (255, 255, 255), 1, cv2.LINE_AA)

                c_len = min(14, max(6, int((x2 - x1) * 0.14)))
                cv2.line(annotated, (x1, y1), (x1 + c_len, y1), (255, 255, 255), 2)
                cv2.line(annotated, (x1, y1), (x1, y1 + c_len), (255, 255, 255), 2)
                cv2.line(annotated, (x2, y2), (x2 - c_len, y2), (255, 255, 255), 2)
                cv2.line(annotated, (x2, y2), (x2, y2 - c_len), (255, 255, 255), 2)

            elif cls == "electrical_device":
                box_color = (232, 214, 84) if status == "ON" else ((180, 140, 100) if status == "OFF" else (74, 189, 255))
                cv2.rectangle(annotated, (x1, y1), (x2, y2), box_color, 2)
                lbl = item.get("label", f"{item.get('category', 'Device')} [{status}]")
                (lw, lh), _ = cv2.getTextSize(lbl, cv2.FONT_HERSHEY_SIMPLEX, 0.40, 1)
                cv2.rectangle(annotated, (x1, max(0, y1 - lh - 6)), (x1 + lw + 8, y1), box_color, -1)
                cv2.putText(annotated, lbl, (x1 + 4, max(12, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (8, 18, 30), 1, cv2.LINE_AA)

            elif cls == "light":
                is_on = (status == "ON")
                box_color = (60, 210, 255) if is_on else (140, 140, 140)
                cv2.rectangle(annotated, (x1, y1), (x2, y2), box_color, 2 if is_on else 1)
                label = f"Light: {'ON (Illuminated)' if is_on else 'OFF'}"
                (lw, lh), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.36, 1)
                cv2.rectangle(annotated, (x1, max(0, y1 - lh - 4)), (x1 + lw + 4, y1), box_color, -1)
                cv2.putText(annotated, label, (x1 + 2, y1 - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (10, 20, 30), 1, cv2.LINE_AA)

            elif cls == "fan":
                is_on = (status == "ON")
                box_color = (235, 215, 65) if is_on else (140, 140, 140)
                cv2.rectangle(annotated, (x1, y1), (x2, y2), box_color, 2 if is_on else 1)
                label = f"Fan: {'Spinning (Active)' if is_on else 'Static (OFF)'}"
                (lw, lh), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.36, 1)
                cv2.rectangle(annotated, (x1, max(0, y1 - lh - 4)), (x1 + lw + 4, y1), box_color, -1)
                cv2.putText(annotated, label, (x1 + 2, y1 - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (10, 20, 30), 1, cv2.LINE_AA)

            elif cls == "projector":
                is_on = (status == "ON")
                box_color = (70, 70, 240) if is_on else (140, 140, 140)
                cv2.rectangle(annotated, (x1, y1), (x2, y2), box_color, 1)
                label = f"Projector: {'Beam ON' if is_on else 'Standby'}"
                (lw, lh), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.36, 1)
                cv2.rectangle(annotated, (x1, max(0, y1 - lh - 4)), (x1 + lw + 4, y1), box_color, -1)
                cv2.putText(annotated, label, (x1 + 2, y1 - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (255, 255, 255), 1, cv2.LINE_AA)

            else:
                box_color = (200, 180, 42)
                cv2.rectangle(annotated, (x1, y1), (x2, y2), box_color, 1)

        # Top CCTV Header HUD Bar
        cv2.rectangle(annotated, (0, 0), (w, 32), (8, 18, 30), -1)
        dev_sum = analysis.get("detected_devices_summary", {})
        hud_cam = f"CAM-{analysis.get('classroom_id','302')} [LIVE]"
        hud_occ = f"OCCUPANCY: {analysis.get('occupancy_status','').upper()} ({analysis.get('people_count',0)} people)"
        if dev_sum.get("is_demonstration_fixture"):
            hud_app = f"FANS: {analysis['fans']['on']}/{analysis['fans']['total']} ON | LIGHTS: {analysis['lights']['on']}/{analysis['lights']['total']} ON"
        else:
            hud_app = f"DEVICES DETECTED: {dev_sum.get('total_detected', 0)} | {analysis.get('latency_ms', 0)}ms"
        cv2.putText(annotated, f"{hud_cam}  |  {hud_occ}  |  {hud_app}", (10, 21),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.41, (235, 245, 255), 1, cv2.LINE_AA)
        cv2.circle(annotated, (w - 18, 16), 5, (0, 230, 80), -1)

        # Bottom AI Estimate Disclaimer Banner
        cv2.rectangle(annotated, (0, h - 26), (w, h), (7, 16, 26), -1)
        disclaimer = (
            f"AI ESTIMATE (Conf: {int(analysis['occupancy_confidence']*100)}%) | "
            "NO PHYSICAL SENSORS · DEVICE STATE ESTIMATED SEPARATELY FROM DETECTION"
        )
        cv2.putText(annotated, disclaimer, (10, h - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.35, (84, 214, 232), 1, cv2.LINE_AA)

        return annotated

# Global singleton engine
ai_engine = CameraAIEngine()
