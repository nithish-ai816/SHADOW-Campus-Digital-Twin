"""
SHADOW - Vision, AI Occupancy, Timetable & Electrical Device Inventory Pages:
- Live Camera Monitoring (Real OpenCV USB/RTSP + Non-Blocking Background Thread)
- AI Occupancy Detection (YOLOv8n Person-Class + Event Persistence)
- Timetable Management (CRUD + Conflict Prevention + Local-Time Evaluation)
- Device Inventory (Category CRUD + P_est = sum(n_i * p_i) in W & kW)
"""

from __future__ import annotations

import base64
import time
from datetime import date, datetime

import cv2
import pandas as pd
import streamlit as st

from camera_ai import ai_engine
from shadow_core.config import ASSETS_DIR, UPLOADS_DIR
from shadow_core.camera_service import get_camera_manager
from shadow_core.database import (
    Building,
    Camera,
    ElectricalDevice,
    Floor,
    OccupancyEvent,
    Room,
    TimetableEntry,
    get_room_estimated_load,
    get_session,
    get_setting,
    set_setting,
)
from shadow_core.waste_engine_db import waste_detector
from shadow_ui.auth_pages import has_permission
from shadow_ui.theme import render_page_header, status_pill


DEVICE_CATEGORIES = [
    "Ceiling Fan",
    "LED Light",
    "Air Conditioner",
    "Projector",
    "Computer",
    "Lab Equipment",
    "Other",
]

CATEGORY_DEFAULT_WATTS = {
    "Ceiling Fan": 75.0,
    "LED Light": 20.0,
    "Air Conditioner": 1500.0,
    "Projector": 250.0,
    "Display / Monitor": 120.0,
    "Computer / Laptop": 90.0,
    "Computer": 150.0,
    "Lab Equipment": 500.0,
    "Other": 100.0,
}


def _render_live_telemetry_body(cam_mgr, sel_room: str, b_code: str) -> None:
    snap = cam_mgr.get_snapshot()

    if snap["connection_status"] == "CONNECTED" and snap["is_demonstration"]:
        st.warning("DEMONSTRATION FALLBACK ACTIVE: Displaying recorded/synthetic demonstration footage, NOT a live hardware camera.")
    elif snap["connection_status"] == "RECONNECTING":
        st.warning(
            f"RECONNECTING (Attempt {snap.get('reconnect_attempts', 0)}): {snap['last_error']} — Occupancy safely marked **UNKNOWN**."
        )
    elif snap["connection_status"] in ("UNAVAILABLE", "ERROR"):
        st.error(f"Camera Error: {snap['last_error']} — Occupancy safely marked as **UNKNOWN** (shutdown blocked).")

    col_vid, col_meta = st.columns([1.55, 1.05], gap="medium")

    with col_vid:
        st.markdown(f"#### 🎥 Live Feed — {snap['camera_name']} (Block {b_code} · Room {sel_room})")
        jpg = snap.get("jpeg_bytes")
        if jpg:
            b64_img = base64.b64encode(jpg).decode("utf-8")
            border_col = "#35d69a" if snap["is_real_camera"] else "#ffbd4a"
            st.markdown(
                f'<img src="data:image/jpeg;base64,{b64_img}" '
                f'style="width:100%;border-radius:14px;border:2px solid {border_col};box-shadow:0 8px 24px rgba(15,23,42,0.12);" />',
                unsafe_allow_html=True,
            )
        elif snap["annotated_frame"] is not None:
            ok_enc, buf = cv2.imencode(".jpg", snap["annotated_frame"])
            if ok_enc:
                b64_img = base64.b64encode(buf).decode("utf-8")
                border_col = "#35d69a" if snap["is_real_camera"] else "#ffbd4a"
                st.markdown(
                    f'<img src="data:image/jpeg;base64,{b64_img}" '
                    f'style="width:100%;border-radius:14px;border:2px solid {border_col};box-shadow:0 8px 24px rgba(15,23,42,0.12);" />',
                    unsafe_allow_html=True,
                )
        else:
            st.markdown(
                '<div class="shadow-card" style="text-align:center;padding:70px 20px;background:#061424">'
                '<div style="font-size:36px">📷</div>'
                '<div style="font-size:15px;font-weight:700;color:#f0f7ff;margin-top:8px">Camera Feed Idle</div>'
                '<div style="font-size:13px;color:#7fa3bf;margin-top:4px">'
                'Click <b>▶ Start Camera</b> or <b>📸 Capture Single Frame</b> above to connect your live laptop/USB webcam.'
                '</div></div>',
                unsafe_allow_html=True,
            )

    with col_meta:
        st.markdown("#### Telemetry & AI Detection Status")
        an = snap["analysis"]
        p_count = an["people_count"] if an else "—"
        occ_lbl = ("OCCUPIED" if an["people_count"] > 0 else "EMPTY") if an else "UNKNOWN"
        last_dt = snap["last_detection_time"].strftime("%Y-%m-%d %H:%M:%S") if snap["last_detection_time"] else "Never"

        st.markdown(
            f'<div class="shadow-card">'
            f'<div style="display:flex;justify-content:space-between;align-items:center">'
            f'<b>Camera: {snap["camera_name"]}</b>'
            f'{status_pill(snap["connection_status"])}'
            f'</div><hr style="margin:8px 0;border-color:#143d5d">'
            f'<div style="font-size:13px;color:#cfe3f7;line-height:1.75">'
            f'<b>Block / Room:</b> Block {b_code} · Room {sel_room}<br>'
            f'<b>Pipeline Status:</b> `{snap.get("processing_status", "IDLE")}` · '
            f'<b>FPS:</b> `{snap.get("fps_capture", 0.0)}` · '
            f'<b>AI Latency:</b> `{snap.get("inference_latency_ms", 0.0)} ms`<br>'
            f'<b>AI Model:</b> {snap["model_used"]}<br>'
            f'<b>Detected People Count:</b> <span style="font-size:18px;font-weight:800;color:#f0f7ff">{p_count}</span> '
            f'&nbsp;{status_pill(occ_lbl)}<br>'
            f'<b>Last Detection Update:</b> {last_dt} · <b>Frames:</b> {snap["frames_captured"]}'
            f'</div></div>',
            unsafe_allow_html=True,
        )

        # ELECTRICAL DEVICES DETECTED summary panel
        dev_sum = (an or {}).get("detected_devices_summary", {})
        tot_dev = int(dev_sum.get("total_detected", 0))
        cat_counts = dev_sum.get("counts_by_category", {})
        st_counts = dev_sum.get("state_counts", {})
        avg_d_conf = int(float(dev_sum.get("avg_confidence", 0.0)) * 100)
        dev_updated = dev_sum.get("last_updated", "Never")
        cat_summary_str = ", ".join([f"{k}: {v}" for k, v in cat_counts.items()]) if cat_counts else "None detected in current view"
        unsup_cats = dev_sum.get("unsupported_categories", [])

        st.markdown(
            f'<div class="shadow-card" style="border-left:4px solid #54d6e8">'
            f'<div class="kpi-title">ELECTRICAL DEVICES DETECTED</div>'
            f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-top:4px">'
            f'<span style="font-size:24px;font-weight:800;color:#54d6e8">{tot_dev}</span>'
            f'<span style="font-size:12px;color:#7fa3bf">Avg Confidence: <b>{avg_d_conf}%</b></span>'
            f'</div>'
            f'<div style="font-size:12.5px;color:#cfe3f7;line-height:1.65;margin-top:6px">'
            f'<b>Categories:</b> {cat_summary_str}<br>'
            f'<b>Operating State (Verified Separately):</b> '
            f'<span style="color:#35d69a">ON={st_counts.get("ON", 0)}</span> · '
            f'<span style="color:#9bbbd9">OFF={st_counts.get("OFF", 0)}</span> · '
            f'<span style="color:#ffbd4a">UNKNOWN={st_counts.get("UNKNOWN", 0)}</span><br>'
            f'<b>Last Update:</b> {dev_updated}'
            f'</div></div>',
            unsafe_allow_html=True,
        )

        if unsup_cats and not dev_sum.get("is_demonstration_fixture"):
            st.caption(
                f"Model class audit (`{snap['model_used']}`): COCO weights detect `person`, `Display / Monitor`, and "
                f"`Computer / Laptop` live. Custom/finetuned YOLO weights (`models/shadow_devices_yolo.pt`) are required "
                f"for `{', '.join(unsup_cats)}` — no fake boxes are generated."
            )

        if an and an.get("detection_boxes"):
            tracked_rows = []
            for b in an["detection_boxes"]:
                if b["class"] == "person":
                    tracked_rows.append({
                        "Track": b.get("track_id", "P"),
                        "Type": "Person",
                        "State": b.get("status", "Detected"),
                        "Conf": f"{int(b['confidence']*100)}%",
                        "BBox": str(b["box"]),
                    })
                elif b["class"] in ("electrical_device", "fan", "light", "projector", "ac"):
                    tracked_rows.append({
                        "Track": b.get("track_id", "DEV"),
                        "Type": b.get("category", b["class"]),
                        "State": b.get("status", "UNKNOWN"),
                        "Conf": f"{int(b['confidence']*100)}%",
                        "BBox": str(b["box"]),
                    })
            if tracked_rows:
                st.dataframe(pd.DataFrame(tracked_rows), use_container_width=True, hide_index=True)


def render_live_camera_page() -> None:
    render_page_header(
        "Live Camera Monitoring",
        "Real hardware webcam / RTSP camera connection with non-blocking YOLOv8n person detection and DB persistence.",
        badge_text="Priority Demo Feature",
    )

    cam_mgr = get_camera_manager()
    with get_session() as db:
        rooms = db.query(Room).order_by(Room.room_number).all()
        buildings = {b.id: b for b in db.query(Building).all()}
        cameras = {c.room_id: c for c in db.query(Camera).all()}
        recent_events = db.query(OccupancyEvent).order_by(OccupancyEvent.detected_at.desc()).limit(15).all()
        r_map = {r.id: r.room_number for r in rooms}

    room_numbers = [r.room_number for r in rooms]
    if not room_numbers:
        st.warning("No rooms configured. Add a room first.")
        return

    default_room = st.session_state.get("selected_cam_room", "302")
    def_idx = room_numbers.index(default_room) if default_room in room_numbers else 0

    with st.container(border=True):
        c1, c2, c3, c4 = st.columns([1.1, 1.4, 1.3, 1.1], gap="small")
        with c1:
            sel_room = st.selectbox("Assigned Room", room_numbers, index=def_idx, key="cam_sel_room")
            st.session_state.selected_cam_room = sel_room
        rm_obj = next(r for r in rooms if r.room_number == sel_room)
        b_obj = buildings.get(rm_obj.building_id)
        cam_db = cameras.get(rm_obj.id)
        cam_name = cam_db.camera_name if cam_db else f"CAM-{sel_room}"

        with c2:
            src_mode = st.selectbox(
                "Camera Source",
                [
                    "Real Laptop / USB Webcam",
                    "RTSP / IP Camera Stream",
                    "Demo Video File (Explicitly Labelled)",
                    "Synthetic Demo Fallback (Explicitly Labelled)",
                ],
                key="cam_src_mode",
            )
        with c3:
            if "USB" in src_mode:
                src_val = st.number_input("USB Camera Device Index", min_value=0, max_value=5, value=0, step=1, key="cam_usb_idx")
                src_type = "usb"
            elif "RTSP" in src_mode:
                src_val = st.text_input("RTSP Stream URL", value="rtsp://admin:12345@192.168.1.100:554/live", key="cam_rtsp_url")
                src_type = "rtsp"
            elif "Video" in src_mode:
                mp4s = sorted([f.name for f in ASSETS_DIR.glob("*.mp4")])
                sel_vid = st.selectbox("Select Recorded Video", mp4s or ["A101_empty_room_energy_waste.mp4"], key="cam_demo_vid")
                src_val = str(ASSETS_DIR / sel_vid)
                src_type = "video_file"
            else:
                src_val = st.selectbox("Demo Scenario", ["waste_scenario", "occupied_class", "clean_standby"], key="cam_syn_scen")
                src_type = "synthetic"
        with c4:
            auto_sms = st.checkbox("Auto SMS on Waste", value=False, key="cam_auto_sms", help="Automatically trigger SMS if waste threshold exceeded")
            live_refresh = st.checkbox("Auto-Stream Live Feed", value=True, key="cam_live_refresh", help="Continuously refresh preview & AI detections without full page reload")

        conf_th = float(get_setting("confidence_threshold", "0.40"))
        b_start, b_stop, b_snap, b_eval = st.columns(4, gap="small")
        with b_start:
            if st.button("▶ Start Camera", type="primary", use_container_width=True, key="cam_btn_start"):
                cam_mgr.configure(
                    room_number=sel_room,
                    camera_name=cam_name,
                    source_type=src_type,
                    source_value=src_val,
                    conf_threshold=conf_th,
                    process_interval_s=0.35,
                    auto_trigger_sms=auto_sms,
                )
                ok, msg = cam_mgr.start()
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)
        with b_stop:
            if st.button("⏹ Stop Camera", use_container_width=True, key="cam_btn_stop"):
                cam_mgr.stop()
                st.info("Camera stopped safely.")
        with b_snap:
            if st.button("📸 Capture Single Frame", use_container_width=True, key="cam_btn_snap"):
                cam_mgr.configure(
                    room_number=sel_room,
                    camera_name=cam_name,
                    source_type=src_type,
                    source_value=src_val,
                    conf_threshold=conf_th,
                    process_interval_s=0.35,
                    auto_trigger_sms=auto_sms,
                )
                ok, msg = cam_mgr.capture_single_snapshot()
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)
        with b_eval:
            if st.button("⚡ Run Waste Check Now", use_container_width=True, key="cam_btn_waste"):
                snap_now = cam_mgr.get_snapshot()
                is_conn = snap_now["connection_status"] == "CONNECTED" and snap_now["analysis"] is not None
                p_cnt = snap_now["analysis"]["people_count"] if is_conn else None
                res = waste_detector.evaluate_room(
                    room_number=sel_room,
                    camera_connected=is_conn,
                    occupancy_count=p_cnt,
                    trigger_sms=auto_sms,
                    is_demonstration=snap_now["is_demonstration"],
                    device_operating_summary=(snap_now["analysis"] or {}).get("detected_devices_summary"),
                )
                st.toast(res.get("note", "Evaluated."))

    b_code_cur = b_obj.code if b_obj else "A"
    if live_refresh and cam_mgr.is_running:
        @st.fragment(run_every=0.5)
        def _live_stream_fragment():
            _render_live_telemetry_body(cam_mgr, sel_room, b_code_cur)

        _live_stream_fragment()
    else:
        _render_live_telemetry_body(cam_mgr, sel_room, b_code_cur)

    st.markdown("#### 📜 Stored Occupancy Detection History (SQLite)")
    if recent_events:
        ev_df = pd.DataFrame([
            {
                "Timestamp": e.detected_at.strftime("%Y-%m-%d %H:%M:%S"),
                "Room": r_map.get(e.room_id, str(e.room_id)),
                "People Count": e.detected_people_count,
                "Status": e.occupancy_status,
                "Confidence": f"{int(e.confidence*100)}%",
                "Model": e.model_used,
                "Source": e.source_mode,
                "Mode": "Demo Fallback" if e.is_demonstration else "Live Camera",
            }
            for e in recent_events
        ])
        st.dataframe(ev_df, use_container_width=True, hide_index=True)
    else:
        st.info("No occupancy detection events recorded yet. Start camera or capture a frame.")


def render_ai_occupancy_page() -> None:
    render_page_header(
        "AI Occupancy Detection Engine",
        "YOLOv8n person-class occupancy verification, confidence tuning, and UNKNOWN fail-safe rules.",
        badge_text=ai_engine.model_used,
    )

    c1, c2 = st.columns([1.0, 1.4], gap="medium")
    with c1:
        with st.container(border=True):
            st.markdown("#### ⚙️ AI Engine Configuration")
            st.write(f"**Loaded Model:** `{ai_engine.model_used}`")
            st.write(f"**Weights Path:** `{ai_engine.weights_path}` (Exists: `{ai_engine.weights_path.exists()}`)")
            st.write(f"**Privacy Rule:** Person class (COCO class 0) only. No facial recognition or identity tracking.")

            curr_conf = float(get_setting("confidence_threshold", "0.40"))
            curr_int = int(float(get_setting("confirmation_interval_sec", "10")))
            new_conf = st.slider("Detection Confidence Threshold", 0.15, 0.90, curr_conf, 0.05, key="ai_conf_slider")
            new_int = st.slider("DB Confirmation Logging Interval (sec)", 2, 60, curr_int, 1, key="ai_int_slider")
            if st.button("Save AI Parameters", type="primary", use_container_width=True, key="ai_save_cfg"):
                set_setting("confidence_threshold", f"{new_conf:.2f}", st.session_state.current_user["username"])
                set_setting("confirmation_interval_sec", str(new_int), st.session_state.current_user["username"])
                ai_engine.conf_threshold = new_conf
                st.success("AI detection parameters saved to database.")

    with c2:
        st.markdown("#### 🏫 Room-wise Occupancy State (DB)")
        with get_session() as db:
            rooms = db.query(Room).order_by(Room.room_number).all()
            cams = {c.room_id: c for c in db.query(Camera).all()}
            rows = []
            for r in rooms:
                cam = cams.get(r.id)
                eff_occ = "UNKNOWN" if (not cam or cam.connection_status in ("UNAVAILABLE", "ERROR")) else r.occupancy_status
                rows.append({
                    "Room": r.room_number,
                    "Camera": cam.camera_name if cam else "None",
                    "Cam Status": cam.connection_status if cam else "UNASSIGNED",
                    "People Count": r.last_people_count if eff_occ != "UNKNOWN" else "UNKNOWN",
                    "Occupancy Status": eff_occ,
                    "Updated": r.updated_at.strftime("%Y-%m-%d %H:%M"),
                })
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.markdown("#### 📊 Recent AI Occupancy Events")
    with get_session() as db:
        events = db.query(OccupancyEvent).order_by(OccupancyEvent.detected_at.desc()).limit(30).all()
        r_map = {r.id: r.room_number for r in db.query(Room).all()}
    if events:
        st.dataframe(
            pd.DataFrame([
                {
                    "ID": e.id,
                    "Time": e.detected_at.strftime("%Y-%m-%d %H:%M:%S"),
                    "Room": r_map.get(e.room_id, "?"),
                    "Detected People": e.detected_people_count,
                    "Status": e.occupancy_status,
                    "Confidence": f"{e.confidence:.2f}",
                    "Model": e.model_used,
                    "Type": "Demo" if e.is_demonstration else "Real",
                }
                for e in events
            ]),
            use_container_width=True,
            hide_index=True,
        )


def render_timetable_page() -> None:
    render_page_header(
        "Timetable Management Engine",
        "Configure campus schedules, detect conflicts, handle cancelled/free periods, and evaluate active room status.",
    )

    with get_session() as db:
        buildings = {b.id: b for b in db.query(Building).all()}
        floors = {f.id: f for f in db.query(Floor).all()}
        rooms = db.query(Room).order_by(Room.room_number).all()
        r_map = {r.id: r for r in rooms}
        entries = db.query(TimetableEntry).order_by(TimetableEntry.schedule_date.desc(), TimetableEntry.start_time).all()

        # Live Local-Time Evaluation Table
        now_dt = datetime.now()
        live_rows = []
        for r in rooms:
            tt = waste_detector.check_room_timetable(db, r.id, now_dt)
            live_rows.append({
                "Room": r.room_number,
                "Current Local Time": now_dt.strftime("%H:%M"),
                "Scheduled Status": "Scheduled" if tt["is_scheduled"] else "No Class / Free",
                "Active Subject": tt["subject"],
                "Faculty": tt["faculty"],
                "Window": tt["window"],
            })

    st.markdown("#### 🕒 Live Schedule Evaluation (Current Local Time)")
    st.dataframe(pd.DataFrame(live_rows), use_container_width=True, hide_index=True)

    st.markdown("#### 📋 Configured Timetable Records")
    if entries:
        tt_df = pd.DataFrame([
            {
                "ID": e.id,
                "Room": r_map[e.room_id].room_number if e.room_id in r_map else "?",
                "Subject": e.subject,
                "Faculty": e.faculty_name,
                "Date": e.schedule_date,
                "Start": e.start_time,
                "End": e.end_time,
                "Status": e.status,
            }
            for e in entries
        ])
        st.dataframe(tt_df, use_container_width=True, hide_index=True)
    else:
        st.info("No timetable entries configured.")

    if not has_permission("manage_campus"):
        return

    t_add, t_edit, t_del = st.tabs(["➕ Add Timetable Slot", "✏️ Edit / Cancel Class", "🗑️ Delete Entry"])
    with t_add:
        with st.form("tt_add_form"):
            r_opts = {f"Room {r.room_number} (Block {buildings[r.building_id].code})": r for r in rooms}
            sel_r_lbl = st.selectbox("Room", list(r_opts.keys()))
            subj = st.text_input("Subject / Course", placeholder="CS405 - Embedded Systems")
            fac = st.text_input("Faculty Name", placeholder="Dr. K. Ramesh")
            c1, c2, c3 = st.columns(3)
            with c1:
                use_daily = st.checkbox("Repeat Daily", value=False)
                s_date = st.date_input("Date", value=date.today())
            with c2:
                t_start = st.time_input("Start Time", value=datetime.strptime("10:00", "%H:%M").time())
            with c3:
                t_end = st.time_input("End Time", value=datetime.strptime("11:00", "%H:%M").time())
            status_val = st.selectbox("Slot Status", ["Scheduled", "Free", "Cancelled"])
            sub_tt = st.form_submit_button("Add Timetable Entry", use_container_width=True)

        if sub_tt:
            rm = r_opts[sel_r_lbl]
            st_str = t_start.strftime("%H:%M")
            et_str = t_end.strftime("%H:%M")
            dt_str = "DAILY" if use_daily else s_date.strftime("%Y-%m-%d")
            if st_str >= et_str:
                st.error("End time must be after Start time.")
            elif not subj.strip():
                st.error("Subject name is required.")
            else:
                # Check overlapping conflicts for Scheduled slots
                conflict = False
                if status_val == "Scheduled":
                    with get_session() as db:
                        existing = db.query(TimetableEntry).filter(
                            TimetableEntry.room_id == rm.id,
                            TimetableEntry.status == "Scheduled",
                            TimetableEntry.schedule_date.in_([dt_str, "DAILY"]),
                        ).all()
                        for ex in existing:
                            if not (et_str <= ex.start_time or st_str >= ex.end_time):
                                conflict = True
                                st.error(f"Schedule Conflict with '{ex.subject}' ({ex.start_time} - {ex.end_time}).")
                                break
                if not conflict:
                    with get_session() as db:
                        db.add(
                            TimetableEntry(
                                building_id=rm.building_id,
                                floor_id=rm.floor_id,
                                room_id=rm.id,
                                subject=subj.strip(),
                                faculty_name=fac.strip() or "Faculty",
                                schedule_date=dt_str,
                                start_time=st_str,
                                end_time=et_str,
                                status=status_val,
                            )
                        )
                    st.success("Timetable entry saved.")
                    st.rerun()

    with t_edit:
        if entries:
            e_opts = {f"ID {e.id}: Room {r_map[e.room_id].room_number} | {e.subject} ({e.start_time}-{e.end_time})": e for e in entries}
            sel_e_lbl = st.selectbox("Select Entry", list(e_opts.keys()), key="tt_e_sel")
            e_obj = e_opts[sel_e_lbl]
            with st.form("tt_edit_form"):
                esub = st.text_input("Subject", value=e_obj.subject)
                efac = st.text_input("Faculty", value=e_obj.faculty_name)
                estat = st.selectbox("Status", ["Scheduled", "Free", "Cancelled"], index=["Scheduled", "Free", "Cancelled"].index(e_obj.status))
                if st.form_submit_button("Update Entry", use_container_width=True):
                    with get_session() as db:
                        row = db.get(TimetableEntry, e_obj.id)
                        if row:
                            row.subject = esub.strip()
                            row.faculty_name = efac.strip()
                            row.status = estat
                    st.success("Timetable updated.")
                    st.rerun()

    with t_del:
        if entries:
            d_opts = {f"ID {e.id}: Room {r_map[e.room_id].room_number} | {e.subject}": e.id for e in entries}
            sel_d_lbl = st.selectbox("Select Entry to Delete", list(d_opts.keys()), key="tt_d_sel")
            if st.button("Confirm Delete Entry", type="primary", key="tt_d_btn"):
                with get_session() as db:
                    row = db.get(TimetableEntry, d_opts[sel_d_lbl])
                    if row:
                        db.delete(row)
                st.success("Entry deleted.")
                st.rerun()


def render_device_inventory_page() -> None:
    render_page_header(
        "Electrical Device Inventory",
        "Inventory-based estimated load calculation: P_est = Σ(n_i × p_i) in Watts & kW (not physical meter readings).",
        badge_text="Inventory Estimation",
    )

    with get_session() as db:
        rooms = db.query(Room).order_by(Room.room_number).all()
        devices = db.query(ElectricalDevice).order_by(ElectricalDevice.room_id, ElectricalDevice.id).all()

    r_opts = {f"Room {r.room_number} — {r.room_name}": r for r in rooms}
    sel_r_lbl = st.selectbox("Filter / Manage Room", ["All Rooms"] + list(r_opts.keys()), key="di_room_filter")

    filtered_devs = devices if sel_r_lbl == "All Rooms" else [d for d in devices if d.room_id == r_opts[sel_r_lbl].id]
    r_num_map = {r.id: r.room_number for r in rooms}

    tot_w = sum(d.total_watts for d in filtered_devs)
    tot_kw = round(tot_w / 1000.0, 3)
    tot_qty = sum(d.quantity for d in filtered_devs if d.is_active)

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown(f'<div class="shadow-card"><div class="kpi-title">Active Device Units</div><div class="kpi-val">{tot_qty}</div><div class="kpi-sub">Configured inventory units</div></div>', unsafe_allow_html=True)
    with c2:
        st.markdown(f'<div class="shadow-card"><div class="kpi-title">Estimated Load (Watts)</div><div class="kpi-val">{tot_w:,.0f} W</div><div class="kpi-sub">Inventory formula Σ(n_i × p_i)</div></div>', unsafe_allow_html=True)
    with c3:
        st.markdown(f'<div class="shadow-card"><div class="kpi-title">Estimated Load (kW)</div><div class="kpi-val" style="color:#35d69a">{tot_kw:.2f} kW</div><div class="kpi-sub">Inventory-based estimate (non-metered)</div></div>', unsafe_allow_html=True)

    if filtered_devs:
        st.dataframe(
            pd.DataFrame([
                {
                    "ID": d.id,
                    "Room": r_num_map.get(d.room_id, "?"),
                    "Device Name": d.device_name,
                    "Category": d.category,
                    "Qty": d.quantity,
                    "Unit Wattage (W)": d.estimated_wattage_w,
                    "Est. Load (W)": d.total_watts,
                    "Est. Load (kW)": d.total_kw,
                    "Status": "Active" if d.is_active else "Inactive",
                }
                for d in filtered_devs
            ]),
            use_container_width=True,
            hide_index=True,
        )

    if not has_permission("manage_campus"):
        return

    t1, t2 = st.tabs(["➕ Add Electrical Device", "✏️ Edit Wattage / Qty & Manage"])
    with t1:
        with st.form("di_add_form"):
            rm_sel = st.selectbox("Assign to Room", list(r_opts.keys()))
            cat = st.selectbox("Device Category", DEVICE_CATEGORIES)
            dname = st.text_input("Device Name", value=cat)
            qty = st.number_input("Quantity", min_value=1, max_value=200, value=1, step=1)
            watt = st.number_input("Estimated Wattage per Unit (W)", min_value=1.0, max_value=20000.0, value=float(CATEGORY_DEFAULT_WATTS[cat]), step=5.0)
            active = st.checkbox("Active in Room Inventory", value=True)
            st.caption("Illustrative starter ratings: Fan 75 W · LED Light 20 W · Projector 250 W · AC 1500 W. Adjust to match actual nameplate specs.")
            if st.form_submit_button("Add Device to Room", use_container_width=True):
                rm = r_opts[rm_sel]
                with get_session() as db:
                    db.add(
                        ElectricalDevice(
                            room_id=rm.id,
                            device_name=dname.strip() or cat,
                            category=cat,
                            quantity=int(qty),
                            estimated_wattage_w=float(watt),
                            is_active=active,
                        )
                    )
                st.success(f"Added {qty}x {dname} ({watt}W each) to Room {rm.room_number}.")
                st.rerun()

    with t2:
        if filtered_devs:
            d_opts = {f"ID {d.id}: Room {r_num_map.get(d.room_id)} | {d.quantity}x {d.device_name} ({d.estimated_wattage_w}W)": d for d in filtered_devs}
            sel_d = st.selectbox("Select Device to Edit", list(d_opts.keys()), key="di_ed_sel")
            d_obj = d_opts[sel_d]
            with st.form("di_edit_watt_form"):
                ec1, ec2, ec3 = st.columns(3)
                with ec1:
                    ed_name = st.text_input("Device Name", value=d_obj.device_name)
                with ec2:
                    ed_qty = st.number_input("Quantity", min_value=1, max_value=200, value=int(d_obj.quantity), step=1)
                with ec3:
                    ed_watt = st.number_input("Configured Wattage (W)", min_value=1.0, max_value=20000.0, value=float(d_obj.estimated_wattage_w), step=5.0)
                if st.form_submit_button("💾 Save Wattage & Quantity", type="primary", use_container_width=True):
                    with get_session() as db:
                        row = db.get(ElectricalDevice, d_obj.id)
                        if row:
                            row.device_name = ed_name.strip() or row.device_name
                            row.quantity = int(ed_qty)
                            row.estimated_wattage_w = float(ed_watt)
                    st.success("Device wattage & count updated in database.")
                    st.rerun()

            b1, b2 = st.columns(2)
            with b1:
                if st.button("Toggle Active / Inactive", use_container_width=True, key="di_tog_btn"):
                    with get_session() as db:
                        row = db.get(ElectricalDevice, d_obj.id)
                        if row:
                            row.is_active = not row.is_active
                    st.rerun()
            with b2:
                if st.button("Delete Device", type="primary", use_container_width=True, key="di_del_btn"):
                    with get_session() as db:
                        row = db.get(ElectricalDevice, d_obj.id)
                        if row:
                            db.delete(row)
                    st.rerun()
