"""
SHADOW - Campus Digital Twin & Structural Management Pages:
- Dashboard (Overview + 8 KPI Cards + Charts + Live Camera/SMS Summary)
- Campus Digital Twin (CAMPUS -> BUILDINGS -> FLOORS -> ROOMS -> DEVICES)
- Building Management (CRUD)
- Floor Management (CRUD)
- Room Management (CRUD)
"""

from __future__ import annotations

from datetime import datetime
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from shadow_core.camera_service import get_camera_manager
from shadow_core.database import (
    ActivityLog,
    Alert,
    Building,
    Camera,
    ElectricalDevice,
    Floor,
    Room,
    SmsMessageLog,
    TimetableEntry,
    WasteEvent,
    get_room_estimated_load,
    get_session,
    log_activity,
)
from shadow_core.sms_service import sms_service
from shadow_core.waste_engine_db import waste_detector
from shadow_ui.auth_pages import has_permission
from shadow_ui.theme import render_page_header, status_pill


def render_dashboard_page() -> None:
    render_page_header(
        "Campus Energy Digital Twin Dashboard",
        "Non-intrusive camera AI occupancy, timetable-aware waste estimation, and mobile SMS alert overview.",
        badge_text="Live System",
    )

    cam_snap = get_camera_manager().get_snapshot()
    sms_cfg = sms_service.get_configuration_status()

    with get_session() as db:
        buildings = db.query(Building).order_by(Building.code).all()
        floors = db.query(Floor).all()
        rooms = db.query(Room).order_by(Room.room_number).all()
        alerts = db.query(Alert).order_by(Alert.created_at.desc()).limit(10).all()
        unread_alerts = db.query(Alert).filter_by(is_read=False).count()
        waste_events = db.query(WasteEvent).order_by(WasteEvent.detected_at.desc()).limit(25).all()
        sms_logs = db.query(SmsMessageLog).order_by(SmsMessageLog.created_at.desc()).limit(10).all()
        logs = db.query(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(8).all()

        room_loads = {}
        total_connected_kw = 0.0
        for r in rooms:
            _, kw, qty = get_room_estimated_load(db, r.id)
            room_loads[r.id] = (kw, qty)
            total_connected_kw += kw

    occ_rooms = sum(1 for r in rooms if r.occupancy_status == "OCCUPIED")
    empty_rooms = sum(1 for r in rooms if r.occupancy_status == "EMPTY")
    waste_rooms = sum(1 for r in rooms if r.waste_status == "POTENTIAL_WASTE")
    total_waste_kwh = round(sum(w.estimated_waste_kwh for w in waste_events if w.status == "ACTIVE"), 2)

    # Demonstration vs Live Telemetry Clarity Banner
    st.info(
        "All connected electrical loads and energy waste figures are **inventory- and vision-based estimates** "
        "(no physical room energy meters required). Records seeded for campus simulation (e.g., Block A Floor 3 Room 302) "
        "are explicitly tagged as **Demonstration Data** alongside real live camera and SMS records."
    )

    # 8 Required KPI Statistics Cards (2 rows of 4)
    kpis = [
        ("Total Buildings", str(len(buildings)), "Active campus blocks", "#f0f7ff"),
        ("Total Floors", str(len(floors)), "Monitored vertical zones", "#f0f7ff"),
        ("Total Rooms", str(len(rooms)), "Rooms in digital twin", "#f0f7ff"),
        ("Occupied Rooms", str(occ_rooms), "Verified by AI occupancy", "#35d69a"),
        ("Empty Rooms", str(empty_rooms), "0 occupants detected", "#ffbd4a"),
        ("Potential Waste Rooms", str(waste_rooms), f"{unread_alerts} unread alert(s)", "#ff5269"),
        ("Est. Connected Load", f"{total_connected_kw:.2f} kW", "Inventory sum Σ(n_i × p_i)", "#54d6e8"),
        ("Est. Potential Waste", f"{total_waste_kwh:.2f} kWh", "Active unattenuated waste", "#ff5269"),
    ]
    for row_start in (0, 4):
        cols = st.columns(4, gap="medium")
        for idx, col in enumerate(cols):
            title, val, sub, clr = kpis[row_start + idx]
            with col:
                st.markdown(
                    f'<div class="shadow-card">'
                    f'<div class="kpi-title">{title}</div>'
                    f'<div class="kpi-val" style="color:{clr}">{val}</div>'
                    f'<div class="kpi-sub">{sub}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

    # Row: Building Status + Live Camera & SMS Health
    col_l, col_r = st.columns([1.45, 1.0], gap="medium")

    with col_l:
        st.markdown("#### 🏛️ Campus Overview & Building Status")
        if not buildings:
            st.warning("No buildings configured yet. Add one in Building Management.")
        else:
            b_cols = st.columns(min(3, len(buildings)))
            for i, b in enumerate(buildings):
                b_rooms = [r for r in rooms if r.building_id == b.id]
                b_waste = sum(1 for r in b_rooms if r.waste_status == "POTENTIAL_WASTE")
                b_kw = sum(room_loads[r.id][0] for r in b_rooms)
                with b_cols[i % len(b_cols)]:
                    st.markdown(
                        f'<div class="shadow-card">'
                        f'<div style="display:flex;justify-content:space-between;align-items:center">'
                        f'<b style="font-size:15px;color:#f0f7ff">Block {b.code}</b>'
                        f'{status_pill("POTENTIAL_WASTE" if b_waste else "NORMAL")}'
                        f'</div>'
                        f'<div style="font-size:12px;color:#7fa3bf;margin:4px 0 8px">{b.name}</div>'
                        f'<div style="font-size:12.5px;color:#cfe3f7">'
                        f'Rooms: <b>{len(b_rooms)}</b> · Est. Load: <b>{b_kw:.1f} kW</b><br>'
                        f'Waste Alerts: <b style="color:{"#ff5269" if b_waste else "#35d69a"}">{b_waste}</b>'
                        f'</div></div>',
                        unsafe_allow_html=True,
                    )

        st.markdown("#### 📈 Room-wise Estimated Connected Load vs Potential Waste")
        if rooms:
            r_labels = [r.room_number for r in rooms]
            r_kws = [room_loads[r.id][0] for r in rooms]
            r_colors = ["#ff5269" if r.waste_status == "POTENTIAL_WASTE" else "#35d69a" for r in rooms]
            fig = go.Figure(
                data=[
                    go.Bar(
                        x=r_labels,
                        y=r_kws,
                        marker_color=r_colors,
                        hovertemplate="Room %{x}<br>Est. Load: %{y:.2f} kW<extra></extra>",
                    )
                ]
            )
            fig.update_layout(
                height=280,
                margin=dict(l=10, r=10, t=12, b=10),
                paper_bgcolor="#081a2e",
                plot_bgcolor="#040d18",
                font=dict(color="#cfe3f7", size=11),
                yaxis=dict(title="Estimated Load (kW)", gridcolor="#143d5d"),
                xaxis=dict(title="Room Number"),
            )
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

    with col_r:
        st.markdown("#### 📹 Live Camera & YOLO Status")
        cam_status = cam_snap["connection_status"]
        cam_people = cam_snap["analysis"]["people_count"] if cam_snap["analysis"] else "—"
        st.markdown(
            f'<div class="shadow-card">'
            f'<div style="display:flex;justify-content:space-between;align-items:center">'
            f'<b>{cam_snap["camera_name"]} (Room {cam_snap["room_number"]})</b>'
            f'{status_pill(cam_status)}'
            f'</div>'
            f'<div style="font-size:12.5px;color:#a2cbef;margin-top:8px">'
            f'Model: <b>{cam_snap["model_used"]}</b><br>'
            f'Detected People: <b>{cam_people}</b> · Frames Captured: <b>{cam_snap["frames_captured"]}</b>'
            f'</div></div>',
            unsafe_allow_html=True,
        )
        if st.button("Open Live Camera Monitoring →", key="dash_cam_btn", type="primary", use_container_width=True):
            st.session_state.page = "Live Monitoring"
            st.rerun()

        st.markdown("#### 📱 SMS Notification Status")
        st.markdown(
            f'<div class="shadow-card">'
            f'<div style="display:flex;justify-content:space-between;align-items:center">'
            f'<b>Provider: {sms_cfg["provider"].upper()}</b>'
            f'{status_pill("CONNECTED" if sms_cfg["configured"] else "NOT_CONFIGURED")}'
            f'</div>'
            f'<div style="font-size:12px;color:#a2cbef;margin-top:8px">{sms_cfg["details"]}</div>'
            f'<div style="font-size:12px;color:#7fa3bf;margin-top:4px">Total Messages Logged: <b>{len(sms_logs)}</b></div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        if st.button("Open SHADOW Message Center →", key="dash_sms_btn", use_container_width=True):
            st.session_state.page = "Notifications"
            st.rerun()

        st.markdown("#### 🚨 Latest Potential Waste Alerts")
        if not alerts:
            st.success("No potential waste alerts recorded.")
        else:
            for al in alerts[:3]:
                demo_tag = " [DEMO]" if al.is_demonstration else ""
                st.markdown(
                    f'<div class="shadow-card" style="border-left:4px solid #ff5269;padding:12px 14px">'
                    f'<div style="display:flex;justify-content:space-between;font-size:13px">'
                    f'<b>Room {al.room_number} (Block {al.building_code}){demo_tag}</b>'
                    f'{status_pill(al.sms_status)}'
                    f'</div>'
                    f'<div style="font-size:12px;color:#a2cbef;margin-top:4px">{al.message}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

    # Bottom row: Room-wise Potential Waste Ranking & Recent Activity
    c_rank, c_act = st.columns(2, gap="medium")
    with c_rank:
        st.markdown("#### 🏆 Room-wise Potential Waste Ranking")
        rank_rows = []
        for r in rooms:
            kw, qty = room_loads[r.id]
            active_w = sum(w.estimated_waste_kwh for w in waste_events if w.room_id == r.id and w.status == "ACTIVE")
            rank_rows.append({
                "Room": r.room_number,
                "Occupancy": f"{r.occupancy_status} ({r.last_people_count})",
                "Devices": qty,
                "Est. Load (kW)": kw,
                "Est. Waste (kWh)": round(active_w, 2),
                "Status": r.waste_status,
                "Dataset": "Demo" if r.is_demo_data else "Custom/Live",
            })
        rank_df = pd.DataFrame(rank_rows).sort_values(by=["Est. Waste (kWh)", "Est. Load (kW)"], ascending=False)
        st.dataframe(rank_df, use_container_width=True, hide_index=True)

    with c_act:
        st.markdown("#### 📜 Recent System & Audit Activities")
        act_df = pd.DataFrame([
            {
                "Time": l.created_at.strftime("%H:%M:%S"),
                "Actor": l.actor_username,
                "Action": l.action_type,
                "Target": l.target_entity,
                "Detail": l.detail[:75],
            }
            for l in logs
        ])
        st.dataframe(act_df, use_container_width=True, hide_index=True)


def render_digital_twin_page() -> None:
    render_page_header(
        "Campus Digital Twin Hierarchy",
        "Interactive spatial twin: CAMPUS → BUILDINGS → FLOORS → ROOMS → ELECTRICAL DEVICES.",
        badge_text="Digital Twin",
    )

    with get_session() as db:
        buildings = db.query(Building).order_by(Building.code).all()
        floors = db.query(Floor).order_by(Floor.floor_number).all()
        rooms = db.query(Room).order_by(Room.room_number).all()
        devices = db.query(ElectricalDevice).all()
        cameras = db.query(Camera).all()

    b_opts = {f"Block {b.code} — {b.name}": b.id for b in buildings}
    if not b_opts:
        st.warning("No buildings in database. Create one in Building Management.")
        return

    sel_b_lbl = st.selectbox("1. Select Building", list(b_opts.keys()), key="dt_bld")
    sel_bid = b_opts[sel_b_lbl]

    b_floors = [f for f in floors if f.building_id == sel_bid]
    if not b_floors:
        st.info("No floors assigned to this building yet.")
        return

    f_opts = {f"Floor {f.floor_number} — {f.name}": f.id for f in b_floors}
    # Default to Floor 3 if present for smooth demo flow
    def_f_idx = next((i for i, k in enumerate(f_opts.keys()) if "Floor 3" in k), 0)
    sel_f_lbl = st.selectbox("2. Select Floor", list(f_opts.keys()), index=def_f_idx, key="dt_flr")
    sel_fid = f_opts[sel_f_lbl]

    f_rooms = [r for r in rooms if r.floor_id == sel_fid]
    if not f_rooms:
        st.info("No rooms assigned to this floor yet.")
        return

    st.markdown("#### 3. Rooms on Selected Floor")
    r_cols = st.columns(min(3, len(f_rooms)))
    for i, rm in enumerate(f_rooms):
        r_devs = [d for d in devices if d.room_id == rm.id and d.is_active]
        tot_w = sum(d.quantity * d.estimated_wattage_w for d in r_devs)
        tot_qty = sum(d.quantity for d in r_devs)
        cam = next((c for c in cameras if c.room_id == rm.id), None)
        with r_cols[i % len(r_cols)]:
            st.markdown(
                f'<div class="shadow-card">'
                f'<div style="display:flex;justify-content:space-between;align-items:center">'
                f'<b style="font-size:16px">Room {rm.room_number}</b>'
                f'{status_pill(rm.waste_status)}'
                f'</div>'
                f'<div style="font-size:12px;color:#7fa3bf;margin:3px 0 8px">{rm.room_name}</div>'
                f'<div style="font-size:12.5px;color:#cfe3f7">'
                f'Occupancy: <b>{rm.occupancy_status} ({rm.last_people_count})</b><br>'
                f'Configured Devices: <b>{tot_qty}</b> · Est. Load: <b>{tot_w/1000.0:.2f} kW</b><br>'
                f'Camera: <b>{cam.camera_name if cam else "None"}</b> ({cam.connection_status if cam else "N/A"})'
                f'</div></div>',
                unsafe_allow_html=True,
            )

    r_opts = {f"Room {r.room_number} — {r.room_name}": r for r in f_rooms}
    sel_r_lbl = st.selectbox("4. Inspect Room Devices & Schedule", list(r_opts.keys()), key="dt_rm")
    sel_rm = r_opts[sel_r_lbl]

    r_devs = [d for d in devices if d.room_id == sel_rm.id]
    with get_session() as db:
        tt = waste_detector.check_room_timetable(db, sel_rm.id)

    c1, c2 = st.columns([1.3, 1.0], gap="medium")
    with c1:
        st.markdown(f"##### 🔌 Electrical Device Inventory — Room {sel_rm.room_number}")
        if r_devs:
            ddf = pd.DataFrame([
                {
                    "Device": d.device_name,
                    "Category": d.category,
                    "Qty": d.quantity,
                    "Unit Wattage (W)": d.estimated_wattage_w,
                    "Est. Total (W)": d.total_watts,
                    "Est. Total (kW)": d.total_kw,
                    "Active": "Yes" if d.is_active else "Inactive",
                }
                for d in r_devs
            ])
            st.dataframe(ddf, use_container_width=True, hide_index=True)
        else:
            st.info("No devices configured for this room.")

    with c2:
        st.markdown(f"##### 📅 Current Schedule & Quick Actions")
        st.markdown(
            f'<div class="shadow-card">'
            f'<b>Timetable Status:</b> {tt["status_label"]}<br>'
            f'<b>Subject:</b> {tt["subject"]}<br>'
            f'<b>Faculty:</b> {tt["faculty"]}<br>'
            f'<b>Data Source:</b> {"Demonstration Dataset" if sel_rm.is_demo_data else "Campus Operational"}'
            f'</div>',
            unsafe_allow_html=True,
        )
        if st.button(f"📹 Open Room {sel_rm.room_number} in Live Camera →", type="primary", use_container_width=True, key="dt_go_cam"):
            st.session_state.selected_cam_room = sel_rm.room_number
            st.session_state.page = "Live Monitoring"
            st.rerun()


def render_building_management_page() -> None:
    render_page_header("Building Management", "Add, edit, delete, and inspect campus blocks stored in SQLite.")
    if st.button("🏛️ Open Interactive Campus Digital Twin Hierarchy →", key="bm_go_twin", type="secondary"):
        st.session_state.page = "Campus Digital Twin"
        st.rerun()

    with get_session() as db:
        buildings = db.query(Building).order_by(Building.code).all()
        floors = db.query(Floor).all()
        rooms = db.query(Room).all()

    rows = []
    for b in buildings:
        b_flr = sum(1 for f in floors if f.building_id == b.id)
        b_rm = sum(1 for r in rooms if r.building_id == b.id)
        rows.append({"ID": b.id, "Code": b.code, "Building Name": b.name, "Floors": b_flr, "Rooms": b_rm, "Description": b.description})
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    if not has_permission("manage_campus"):
        st.info("Read-only access. Admin or Facility Manager role required to modify buildings.")
        return

    t_add, t_edit, t_del = st.tabs(["➕ Add Building", "✏️ Edit Building", "🗑️ Delete Building"])
    with t_add:
        with st.form("bm_add"):
            bc = st.text_input("Building / Block Code", placeholder="D")
            bn = st.text_input("Building Name", placeholder="Block D - Biotechnology")
            bd = st.text_area("Description", placeholder="Research laboratories & lecture wing")
            if st.form_submit_button("Add Building", use_container_width=True):
                if not bc.strip() or not bn.strip():
                    st.error("Code and Building Name are required.")
                else:
                    try:
                        with get_session() as db:
                            db.add(Building(code=bc.strip().upper(), name=bn.strip(), description=bd.strip()))
                        log_activity(st.session_state.current_user["username"], "BUILDING_ADDED", bc.strip().upper(), bn.strip())
                        st.success(f"Building '{bc.strip().upper()}' added.")
                        st.rerun()
                    except Exception as ex:
                        st.error(f"Error: {ex}")

    with t_edit:
        if buildings:
            sel_b = st.selectbox("Select Building to Edit", [f"{b.code} - {b.name}" for b in buildings], key="bm_e_sel")
            b_obj = next(b for b in buildings if f"{b.code} - {b.name}" == sel_b)
            with st.form("bm_edit"):
                en = st.text_input("Building Name", value=b_obj.name)
                ed = st.text_area("Description", value=b_obj.description or "")
                if st.form_submit_button("Save Changes", use_container_width=True):
                    with get_session() as db:
                        row = db.get(Building, b_obj.id)
                        if row:
                            row.name = en.strip()
                            row.description = ed.strip()
                    st.success("Building updated.")
                    st.rerun()

    with t_del:
        if buildings:
            sel_d = st.selectbox("Select Building to Delete", [f"{b.code} - {b.name}" for b in buildings], key="bm_d_sel")
            d_obj = next(b for b in buildings if f"{b.code} - {b.name}" == sel_d)
            st.warning("Deleting a building removes all its assigned floors and rooms.")
            if st.button("Confirm Delete Building", type="primary", key="bm_d_btn"):
                with get_session() as db:
                    row = db.get(Building, d_obj.id)
                    if row:
                        db.delete(row)
                log_activity(st.session_state.current_user["username"], "BUILDING_DELETED", d_obj.code, "Removed building", "WARNING")
                st.success(f"Deleted Block {d_obj.code}.")
                st.rerun()


def render_floor_management_page() -> None:
    render_page_header("Floor Management", "Create, edit, delete, and assign floors to campus buildings.")

    with get_session() as db:
        buildings = db.query(Building).order_by(Building.code).all()
        floors = db.query(Floor).order_by(Floor.building_id, Floor.floor_number).all()
        rooms = db.query(Room).all()

    b_map = {b.id: b for b in buildings}
    rows = [
        {
            "ID": f.id,
            "Building": f"Block {b_map[f.building_id].code}" if f.building_id in b_map else "—",
            "Floor Number": f.floor_number,
            "Floor Name": f.name,
            "Assigned Rooms": sum(1 for r in rooms if r.floor_id == f.id),
        }
        for f in floors
    ]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    if not has_permission("manage_campus"):
        st.info("Read-only access.")
        return

    t1, t2, t3 = st.tabs(["➕ Add Floor", "✏️ Edit Floor", "🗑️ Delete Floor"])
    with t1:
        with st.form("fm_add"):
            b_sel = st.selectbox("Assign to Building", [f"{b.code} - {b.name}" for b in buildings])
            f_num = st.number_input("Floor Number", min_value=0, max_value=50, value=2, step=1)
            f_name = st.text_input("Floor Name", placeholder="Floor 2 (Second Floor)")
            if st.form_submit_button("Add Floor", use_container_width=True):
                b_obj = next(b for b in buildings if f"{b.code} - {b.name}" == b_sel)
                with get_session() as db:
                    db.add(Floor(building_id=b_obj.id, floor_number=int(f_num), name=f_name.strip() or f"Floor {f_num}"))
                st.success("Floor created.")
                st.rerun()
    with t2:
        if floors:
            f_sel = st.selectbox("Select Floor", [f"ID {f.id}: Block {b_map[f.building_id].code} - {f.name}" for f in floors], key="fm_e_sel")
            f_id = int(f_sel.split(":")[0].replace("ID ", ""))
            f_obj = next(f for f in floors if f.id == f_id)
            with st.form("fm_edit"):
                en = st.text_input("Floor Name", value=f_obj.name)
                efn = st.number_input("Floor Number", min_value=0, max_value=50, value=f_obj.floor_number, step=1)
                if st.form_submit_button("Update Floor", use_container_width=True):
                    with get_session() as db:
                        row = db.get(Floor, f_id)
                        if row:
                            row.name = en.strip()
                            row.floor_number = int(efn)
                    st.success("Floor updated.")
                    st.rerun()
    with t3:
        if floors:
            fd_sel = st.selectbox("Select Floor to Delete", [f"ID {f.id}: Block {b_map[f.building_id].code} - {f.name}" for f in floors], key="fm_d_sel")
            fd_id = int(fd_sel.split(":")[0].replace("ID ", ""))
            if st.button("Confirm Delete Floor", type="primary", key="fm_d_btn"):
                with get_session() as db:
                    row = db.get(Floor, fd_id)
                    if row:
                        db.delete(row)
                st.success("Floor deleted.")
                st.rerun()


def render_room_management_page() -> None:
    render_page_header("Room Management", "Full CRUD for campus classrooms, camera assignment, capacities, and device summaries.")

    with get_session() as db:
        buildings = db.query(Building).order_by(Building.code).all()
        floors = db.query(Floor).order_by(Floor.floor_number).all()
        rooms = db.query(Room).order_by(Room.room_number).all()
        cameras = db.query(Camera).all()
        rows = []
        for r in rooms:
            b = next((x for x in buildings if x.id == r.building_id), None)
            fl = next((x for x in floors if x.id == r.floor_id), None)
            cam = next((c for c in cameras if c.room_id == r.id), None)
            _, kw, qty = get_room_estimated_load(db, r.id)
            rows.append({
                "Room Number": r.room_number,
                "Room Name": r.room_name,
                "Block": b.code if b else "—",
                "Floor": fl.floor_number if fl else "—",
                "Capacity": r.capacity,
                "Camera": cam.camera_name if cam else "None",
                "Devices": qty,
                "Est. Load (kW)": kw,
                "Occupancy": f"{r.occupancy_status} ({r.last_people_count})",
                "Waste Status": r.waste_status,
            })
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    if not has_permission("manage_campus"):
        st.info("Read-only access.")
        return

    t1, t2, t3 = st.tabs(["➕ Add Room", "✏️ Edit Room", "🗑️ Delete Room"])
    with t1:
        b_opts = {f"Block {b.code}": b.id for b in buildings}
        sel_b = st.selectbox("Building", list(b_opts.keys()), key="rm_add_b")
        bid = b_opts[sel_b]
        f_opts = {f"Floor {f.floor_number} ({f.name})": f.id for f in floors if f.building_id == bid}
        with st.form("rm_add_form"):
            f_sel = st.selectbox("Floor", list(f_opts.keys()) if f_opts else ["Create a floor first"])
            r_num = st.text_input("Room Number", placeholder="303")
            r_name = st.text_input("Room Name", placeholder="Room 303 - Seminar Hall")
            r_cap = st.number_input("Seating Capacity", min_value=1, max_value=500, value=40)
            cam_name = st.text_input("Assigned Camera Name", placeholder="CAM-A303")
            cam_type = st.selectbox("Camera Source Type", ["usb", "rtsp", "video_file"])
            cam_uri = st.text_input("Camera Device Index / Stream URI", value="0")
            if st.form_submit_button("Add Classroom", use_container_width=True):
                if not f_opts or not r_num.strip():
                    st.error("Valid Floor and Room Number are required.")
                else:
                    try:
                        with get_session() as db:
                            rm = Room(
                                building_id=bid,
                                floor_id=f_opts[f_sel],
                                room_number=r_num.strip(),
                                room_name=r_name.strip() or f"Room {r_num.strip()}",
                                capacity=int(r_cap),
                            )
                            db.add(rm)
                            db.flush()
                            if cam_name.strip():
                                db.add(
                                    Camera(
                                        room_id=rm.id,
                                        camera_name=cam_name.strip(),
                                        source_type=cam_type,
                                        source_uri=cam_uri.strip() or "0",
                                        device_index=int(cam_uri) if cam_type == "usb" and cam_uri.strip().isdigit() else 0,
                                        is_authorized=True,
                                        connection_status="DISCONNECTED",
                                    )
                                )
                        st.success(f"Room '{r_num.strip()}' saved to database.")
                        st.rerun()
                    except Exception as ex:
                        st.error(f"Could not save room: {ex}")

    with t2:
        if rooms:
            er_sel = st.selectbox("Select Room to Edit", [r.room_number for r in rooms], key="rm_e_sel")
            r_obj = next(r for r in rooms if r.room_number == er_sel)
            with st.form("rm_edit_form"):
                en = st.text_input("Room Name", value=r_obj.room_name)
                ecap = st.number_input("Capacity", min_value=1, max_value=500, value=r_obj.capacity)
                if st.form_submit_button("Update Room", use_container_width=True):
                    with get_session() as db:
                        row = db.get(Room, r_obj.id)
                        if row:
                            row.room_name = en.strip()
                            row.capacity = int(ecap)
                    st.success("Room updated.")
                    st.rerun()

    with t3:
        if rooms:
            dr_sel = st.selectbox("Select Room to Delete", [r.room_number for r in rooms], key="rm_d_sel")
            d_obj = next(r for r in rooms if r.room_number == dr_sel)
            if st.button("Confirm Delete Room", type="primary", key="rm_d_btn"):
                with get_session() as db:
                    row = db.get(Room, d_obj.id)
                    if row:
                        db.delete(row)
                st.success(f"Deleted Room {dr_sel}.")
                st.rerun()
