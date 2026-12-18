"""
SHADOW - Campus Energy Digital Twin for Intelligent Energy Monitoring and Waste Detection
Tagline: "See the room. Understand the load. Detect the waste."

Main Application Entry Point:
- Confirmed Black & Dark Navy-Blue theme
- Strictly 5 Main Collapsible Sidebar Slots (initially collapsed showing only the 5 slots)
- Top Header: Left (Page Title + Breadcrumb), Centre (Search Bar), Right (Notification Bell + Profile Menu)
- Full-stack SQLAlchemy SQLite + YOLOv8n + Real Camera + Real Indian SMS + Dry-Run Shutdown
"""

from __future__ import annotations

from datetime import datetime
import streamlit as st

st.set_page_config(
    page_title="SHADOW | Campus Energy Digital Twin",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

from shadow_core.camera_service import get_camera_manager
from shadow_core.database import Alert, Building, Room, get_session, init_db, log_activity
from shadow_core.sms_service import sms_service
from shadow_ui.auth_pages import render_login_page, render_user_management_page
from shadow_ui.pages_campus import (
    render_building_management_page,
    render_dashboard_page,
    render_digital_twin_page,
    render_floor_management_page,
    render_room_management_page,
)
from shadow_ui.pages_ops import (
    render_alerts_page,
    render_energy_analysis_page,
    render_energy_reports_page,
    render_energy_score_page,
    render_settings_page,
    render_shutdown_control_page,
    render_sms_center_page,
    render_time_management_page,
    render_waste_detection_page,
)
from shadow_ui.pages_vision import (
    render_ai_occupancy_page,
    render_device_inventory_page,
    render_live_camera_page,
    render_timetable_page,
)
from shadow_ui.theme import get_logo_b64, inject_saas_css, status_pill


# Initialize SQLite schema and apply confirmed Black & Dark Navy-Blue theme
init_db()
inject_saas_css()

for key, val in [
    ("logged_in", False),
    ("current_user", None),
    ("page", "Dashboard"),
    ("open_nav_group", None),
    ("show_notif_panel", False),
    ("show_profile_panel", False),
]:
    if key not in st.session_state:
        st.session_state[key] = val

# ─────────────────────────────────────────────────────────
# 1. AUTHENTICATION GATE (SIGN IN + ADD NEW USER)
# ─────────────────────────────────────────────────────────
if not st.session_state.logged_in or not st.session_state.current_user:
    render_login_page()
    st.stop()

user = st.session_state.current_user
cam_snap = get_camera_manager().get_snapshot()
sms_cfg = sms_service.get_configuration_status()

with get_session() as db:
    unread_alerts = db.query(Alert).filter_by(is_read=False).order_by(Alert.created_at.desc()).all()
    all_alerts = db.query(Alert).order_by(Alert.created_at.desc()).limit(6).all()
    all_rooms_db = db.query(Room).order_by(Room.room_number).all()
    all_buildings_db = {b.id: b.code for b in db.query(Building).all()}

unread_count = len(unread_alerts)

# ─────────────────────────────────────────────────────────
# 2. FINAL SIDEBAR NAVIGATION — STRICTLY 5 MAIN SLOTS
# ─────────────────────────────────────────────────────────
NAV_STRUCTURE = [
    (
        "Campus Management",
        "🏛️",
        ["Building Management", "Floor Management", "Room Management"],
    ),
    (
        "Monitoring",
        "📹",
        ["Occupancy Detection", "Live Monitoring", "Device Inventory"],
    ),
    (
        "Energy Management",
        "⚡",
        ["Energy Monitoring", "Energy Analysis", "Energy Reports", "Energy Score"],
    ),
    (
        "Time & Alerts",
        "🔔",
        ["Timetable Management", "Time Management", "Alerts", "Notifications"],
    ),
    (
        "Settings",
        "⚙️",
        ["General Settings", "User Management", "Shutdown Control"],
    ),
]

# Page-to-parent lookup for breadcrumbs
PAGE_TO_PARENT = {"Dashboard": "Overview"}
for _grp, _ico, _subs in NAV_STRUCTURE:
    for _sub in _subs:
        PAGE_TO_PARENT[_sub] = _grp
PAGE_TO_PARENT["Campus Digital Twin"] = "Campus Management"


def navigate_to(target_page: str) -> None:
    st.session_state.page = target_page
    parent = PAGE_TO_PARENT.get(target_page)
    if parent and parent != "Overview":
        st.session_state.open_nav_group = parent
    st.session_state.show_notif_panel = False
    st.session_state.show_profile_panel = False


with st.sidebar:
    logo_b64 = get_logo_b64()
    logo_html = (
        f'<img src="data:image/png;base64,{logo_b64}" style="width:36px;height:36px;object-fit:contain;filter:drop-shadow(0 0 10px rgba(84,214,232,0.45));" />'
        if logo_b64
        else '<span style="font-size:26px;">⚡</span>'
    )
    st.markdown(
        f"""
        <div style="display:flex;align-items:center;gap:10px;padding:4px 4px 14px;border-bottom:1px solid #0e3250;margin-bottom:14px;">
            {logo_html}
            <div>
                <div style="font-size:17px;font-weight:800;letter-spacing:1.5px;color:#f0f7ff;line-height:1.1;">SHADOW</div>
                <div style="font-size:10px;color:#54d6e8;font-weight:600;">Campus Energy Digital Twin</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Render ONLY the 5 main slots initially; sub-options render strictly when clicked
    for idx, (grp_name, grp_icon, sub_pages) in enumerate(NAV_STRUCTURE, start=1):
        is_expanded = st.session_state.open_nav_group == grp_name
        has_active_child = st.session_state.page in sub_pages
        arrow_char = "⌃" if is_expanded else "⌄"

        if st.button(
            f"{grp_icon}  {idx}. {grp_name}   {arrow_char}",
            key=f"sb_grp_{grp_name}",
            type="primary" if (is_expanded or has_active_child) else "secondary",
            use_container_width=True,
        ):
            st.session_state.open_nav_group = None if is_expanded else grp_name
            st.rerun()

        if is_expanded:
            st.markdown('<div class="nav-sub-wrap">', unsafe_allow_html=True)
            for sub in sub_pages:
                is_sub_active = st.session_state.page == sub
                badge = f" ({unread_count})" if sub == "Alerts" and unread_count > 0 else ""
                if st.button(
                    f"•  {sub}{badge}",
                    key=f"sb_sub_{sub}",
                    type="primary" if is_sub_active else "secondary",
                    use_container_width=True,
                ):
                    navigate_to(sub)
                    st.rerun()
            st.markdown("</div>", unsafe_allow_html=True)

# ─────────────────────────────────────────────────────────
# 3. TOP HEADER (Left: Title & Breadcrumb | Centre: Search | Right: Bell & Profile)
# ─────────────────────────────────────────────────────────
cur_page = st.session_state.page
parent_group = PAGE_TO_PARENT.get(cur_page, "Overview")
breadcrumb_str = (
    f"SHADOW / {parent_group} / {cur_page}" if parent_group != "Overview" else "SHADOW / Overview / Dashboard"
)

st.markdown('<div class="topbar-wrap">', unsafe_allow_html=True)
hdr_left, hdr_center, hdr_bell, hdr_prof = st.columns([1.85, 1.85, 0.45, 0.85], gap="small", vertical_alignment="center")

with hdr_left:
    tl_col, home_btn_col = st.columns([2.2, 0.9], gap="small", vertical_alignment="center")
    with tl_col:
        st.markdown(
            f'<div class="breadcrumb-txt">{breadcrumb_str}</div>'
            f'<div class="hdr-title-txt">{cur_page}</div>',
            unsafe_allow_html=True,
        )
    with home_btn_col:
        if cur_page != "Dashboard":
            if st.button("⌂ Overview", key="hdr_home_btn", use_container_width=True):
                navigate_to("Dashboard")
                st.rerun()

with hdr_center:
    search_q = st.text_input(
        "Search",
        placeholder="⌕  Search room, block, alert or section...",
        label_visibility="collapsed",
        key="top_global_search",
    )

with hdr_bell:
    if st.button(f"🔔 {unread_count}", key="hdr_bell_btn", use_container_width=True, help="Notifications"):
        st.session_state.show_notif_panel = not st.session_state.show_notif_panel
        st.session_state.show_profile_panel = False
        st.rerun()

with hdr_prof:
    short_name = user["full_name"].split()[0]
    if st.button(f"👤 {short_name} ▾", key="hdr_prof_btn", use_container_width=True, help="User Profile Menu"):
        st.session_state.show_profile_panel = not st.session_state.show_profile_panel
        st.session_state.show_notif_panel = False
        st.rerun()

st.markdown("</div>", unsafe_allow_html=True)

# ─────────────────────────────────────────────────────────
# 4. TOPBAR POPUP PANELS (Notifications & User Profile) & GLOBAL SEARCH
# ─────────────────────────────────────────────────────────
if st.session_state.show_notif_panel:
    rows_html = ""
    if not all_alerts:
        rows_html = '<div style="color:#7fa3bf;font-size:12.5px;padding:8px 0">No alerts recorded in database.</div>'
    else:
        for al in all_alerts[:5]:
            dot_c = "#ff5269" if al.priority in ("Critical", "High") else ("#ffbd4a" if al.priority == "Warning" else "#7fa3bf")
            rows_html += (
                f'<div class="notif-item">'
                f'<div class="notif-dot" style="background:{dot_c}"></div>'
                f'<div style="flex:1">'
                f'<div style="color:#f0f7ff;font-weight:600">Room {al.room_number} (Block {al.building_code}) — {al.category}</div>'
                f'<div style="color:#8da9c6;font-size:11.5px">{al.created_at.strftime("%H:%M:%S")} · Est. Waste: {al.estimated_waste_kwh:.2f} kWh · SMS: {al.sms_status}</div>'
                f'</div></div>'
            )
    st.markdown(
        f'<div class="popup-panel">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">'
        f'<b style="font-size:14px;color:#f0f7ff">🔔 Notifications ({unread_count} unread)</b>'
        f'<span class="pill pill-blue">SMS: {sms_cfg["provider"].upper()}</span>'
        f'</div>{rows_html}</div>',
        unsafe_allow_html=True,
    )
    nb1, nb2, nb3 = st.columns(3, gap="small")
    with nb1:
        if st.button("View All Alerts →", key="np_alerts", type="primary", use_container_width=True):
            navigate_to("Alerts")
            st.rerun()
    with nb2:
        if st.button("📱 Open Notifications (SMS) →", key="np_sms", use_container_width=True):
            navigate_to("Notifications")
            st.rerun()
    with nb3:
        if st.button("✓ Mark All Read", key="np_read", use_container_width=True):
            with get_session() as db:
                for al in db.query(Alert).filter_by(is_read=False).all():
                    al.is_read = True
            st.session_state.show_notif_panel = False
            st.rerun()

if st.session_state.show_profile_panel:
    st.markdown(
        f'<div class="popup-panel">'
        f'<div style="display:flex;align-items:center;gap:12px">'
        f'<div style="width:42px;height:42px;border-radius:50%;background:#0879ad;display:flex;align-items:center;justify-content:center;font-size:20px">👤</div>'
        f'<div><div style="font-size:15px;font-weight:800;color:#f0f7ff">{user["full_name"]}</div>'
        f'<div style="font-size:12px;color:#54d6e8">{user["role"]} · {user["email"]}</div></div>'
        f'</div></div>',
        unsafe_allow_html=True,
    )
    pc1, pc2, pc3, pc4, pc5 = st.columns(5, gap="small")
    with pc1:
        if st.button("⌂ Overview", key="pp_home", use_container_width=True):
            navigate_to("Dashboard")
            st.rerun()
    with pc2:
        if st.button("🏛️ Campus Twin", key="pp_twin", use_container_width=True):
            navigate_to("Campus Digital Twin")
            st.rerun()
    with pc3:
        if st.button("👥 Users / Password", key="pp_usr", use_container_width=True):
            navigate_to("User Management")
            st.rerun()
    with pc4:
        if st.button("⚙️ General Settings", key="pp_set", use_container_width=True):
            navigate_to("General Settings")
            st.rerun()
    with pc5:
        if st.button("🔴 Sign Out", key="pp_out", type="primary", use_container_width=True):
            log_activity(user["username"], "LOGOUT", user["username"], "User signed out", "SECURITY")
            st.session_state.logged_in = False
            st.session_state.current_user = None
            st.session_state.open_nav_group = None
            st.rerun()

if search_q.strip():
    term = search_q.strip().lower()
    matched_rooms = [
        r for r in all_rooms_db
        if term in f"{r.room_number} {r.room_name} {all_buildings_db.get(r.building_id, '')} {r.waste_status}".lower()
    ]
    matched_pages = [p for p in PAGE_TO_PARENT.keys() if term in p.lower()]
    with st.container(border=True):
        st.markdown(f"**Search Results for `{search_q.strip()}`**")
        if matched_pages:
            p_cols = st.columns(min(4, len(matched_pages)))
            for idx, mp in enumerate(matched_pages[:4]):
                with p_cols[idx]:
                    if st.button(f"Open {mp} →", key=f"sr_pg_{mp}", use_container_width=True):
                        navigate_to(mp)
                        st.rerun()
        if matched_rooms:
            for mr in matched_rooms[:5]:
                rc1, rc2 = st.columns([3, 1])
                with rc1:
                    st.write(f"**Room {mr.room_number}** ({mr.room_name}) — Occupancy: `{mr.occupancy_status}` | Waste: `{mr.waste_status}`")
                with rc2:
                    if st.button(f"Inspect {mr.room_number}", key=f"sr_rm_{mr.room_number}", use_container_width=True):
                        st.session_state.selected_cam_room = mr.room_number
                        navigate_to("Live Monitoring")
                        st.rerun()
        if not matched_pages and not matched_rooms:
            st.info("No matching rooms or sections found.")

# ─────────────────────────────────────────────────────────
# 5. PAGE ROUTING (ALL 17 SUB-PAGES + DASHBOARD OVERVIEW)
# ─────────────────────────────────────────────────────────
PAGE_HANDLERS = {
    "Dashboard": render_dashboard_page,
    "Campus Digital Twin": render_digital_twin_page,
    # 1. Campus Management
    "Building Management": render_building_management_page,
    "Floor Management": render_floor_management_page,
    "Room Management": render_room_management_page,
    # 2. Monitoring
    "Occupancy Detection": render_ai_occupancy_page,
    "Live Monitoring": render_live_camera_page,
    "Device Inventory": render_device_inventory_page,
    # 3. Energy Management
    "Energy Monitoring": render_waste_detection_page,
    "Energy Analysis": render_energy_analysis_page,
    "Energy Reports": render_energy_reports_page,
    "Energy Score": render_energy_score_page,
    # 4. Time & Alerts
    "Timetable Management": render_timetable_page,
    "Time Management": render_time_management_page,
    "Alerts": render_alerts_page,
    "Notifications": render_sms_center_page,
    # 5. Settings
    "General Settings": render_settings_page,
    "User Management": render_user_management_page,
    "Shutdown Control": render_shutdown_control_page,
    # Legacy aliases for seamless internal links
    "Live Camera Monitoring": render_live_camera_page,
    "SMS Message Center": render_sms_center_page,
}

handler = PAGE_HANDLERS.get(cur_page, render_dashboard_page)
handler()
