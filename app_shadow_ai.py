"""
SHADOW - Campus Energy Digital Twin for Intelligent Energy Monitoring and Waste Detection
Tagline: "See the room. Understand the load. Detect the waste."

Main Streamlit Enterprise Application Entry Point.
Connects SpeakIT-inspired SaaS frontend with SQLAlchemy SQLite backend,
real OpenCV + YOLOv8n live camera monitoring, timetable-aware waste detection,
real Indian SMS API integration, and dry-run shutdown simulation.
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
from shadow_core.database import Alert, get_session, init_db, log_activity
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
    render_analytics_reports_page,
    render_settings_page,
    render_shutdown_control_page,
    render_sms_center_page,
    render_waste_detection_page,
)
from shadow_ui.pages_vision import (
    render_ai_occupancy_page,
    render_device_inventory_page,
    render_live_camera_page,
    render_timetable_page,
)
from shadow_ui.theme import get_logo_b64, inject_saas_css, status_pill


# Bootstrap relational SQLite database on startup
init_db()
inject_saas_css()

for key, val in [("logged_in", False), ("current_user", None), ("page", "Dashboard")]:
    if key not in st.session_state:
        st.session_state[key] = val

# 1. AUTHENTICATION GATE (LOGIN PAGE)
if not st.session_state.logged_in or not st.session_state.current_user:
    render_login_page()
    st.stop()

# Active User Metadata & Live Telemetry Summary
user = st.session_state.current_user
cam_snap = get_camera_manager().get_snapshot()
sms_cfg = sms_service.get_configuration_status()
with get_session() as db:
    unread_count = db.query(Alert).filter_by(is_read=False).count()

# 2. SIDEBAR NAVIGATION (All 16 Authenticated Pages + Logout)
NAV_PAGES = [
    ("Dashboard", "📊 Dashboard"),
    ("Campus Digital Twin", "🏛️ Campus Digital Twin"),
    ("Building Management", "🏢 Building Management"),
    ("Floor Management", "🗂️ Floor Management"),
    ("Room Management", "🚪 Room Management"),
    ("Live Camera Monitoring", "📹 Live Camera Monitoring"),
    ("AI Occupancy Detection", "🤖 AI Occupancy Detection"),
    ("Timetable Management", "📅 Timetable Management"),
    ("Device Inventory", "🔌 Device Inventory"),
    ("Energy-Waste Detection", "⚡ Energy-Waste Detection"),
    ("Alerts", "🚨 Alerts"),
    ("SMS Message Center", "📱 SMS Message Center"),
    ("Shutdown Control", "🛡️ Shutdown Control"),
    ("Analytics and Reports", "📈 Analytics and Reports"),
    ("User Management", "👥 User Management"),
    ("Settings", "⚙️ Settings"),
]

with st.sidebar:
    logo_b64 = get_logo_b64()
    logo_html = (
        f'<img src="data:image/png;base64,{logo_b64}" style="width:40px;height:40px;object-fit:contain;" />'
        if logo_b64
        else '<span style="font-size:28px;">⚡</span>'
    )
    st.markdown(
        f"""
        <div style="display:flex;align-items:center;gap:12px;padding:6px 4px 14px;border-bottom:1px solid #1E293B;margin-bottom:12px;">
            {logo_html}
            <div>
                <div style="font-size:18px;font-weight:800;letter-spacing:1.4px;color:#FFFFFF;line-height:1.1;">SHADOW</div>
                <div style="font-size:10.5px;color:#10B981;font-weight:600;">Campus Energy Digital Twin</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    for page_key, page_label in NAV_PAGES:
        is_active = st.session_state.page == page_key
        badge_suffix = f" ({unread_count})" if page_key == "Alerts" and unread_count > 0 else ""
        if st.button(
            f"{page_label}{badge_suffix}",
            key=f"nav_{page_key}",
            type="primary" if is_active else "secondary",
            use_container_width=True,
        ):
            st.session_state.page = page_key
            st.rerun()

    st.markdown("<hr style='border-color:#1E293B;margin:14px 0 10px'>", unsafe_allow_html=True)
    st.caption("See the room. Understand the load. Detect the waste.")
    if st.button("🔴 Sign Out", key="sb_logout", use_container_width=True):
        log_activity(user["username"], "LOGOUT", user["username"], "User signed out", "SECURITY")
        st.session_state.logged_in = False
        st.session_state.current_user = None
        st.rerun()

# 3. TOP ENTERPRISE HEADER BAR
now_str = datetime.now().strftime("%A, %d %b %Y · %I:%M %p")
cam_stat = cam_snap["connection_status"]
sms_stat = "CONNECTED" if sms_cfg["configured"] else "NOT_CONFIGURED"

with st.container():
    st.markdown('<div class="topbar-wrap">', unsafe_allow_html=True)
    h1, h2, h3, h4 = st.columns([2.2, 1.5, 0.9, 1.0], gap="small", vertical_alignment="center")
    with h1:
        st.markdown(
            f'<div style="font-size:14px;font-weight:700;color:#0F172A">Welcome, {user["full_name"]} '
            f'<span class="pill pill-green">{user["role"]}</span></div>'
            f'<div style="font-size:12px;color:#64748B">{now_str}</div>',
            unsafe_allow_html=True,
        )
    with h2:
        st.markdown(
            f'<div style="font-size:11.5px;color:#334155">'
            f'DB: {status_pill("CONNECTED")} &nbsp; '
            f'Cam: {status_pill(cam_stat)} &nbsp; '
            f'SMS: {status_pill(sms_stat)}'
            f'</div>',
            unsafe_allow_html=True,
        )
    with h3:
        if st.button(f"🔔 Alerts ({unread_count})", key="hdr_alerts", use_container_width=True):
            st.session_state.page = "Alerts"
            st.rerun()
    with h4:
        if st.button("👤 Sign Out", key="hdr_logout", use_container_width=True):
            log_activity(user["username"], "LOGOUT", user["username"], "Header sign out", "SECURITY")
            st.session_state.logged_in = False
            st.session_state.current_user = None
            st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

# 4. PAGE ROUTING (ALL 16 AUTHENTICATED PAGES)
PAGE_HANDLERS = {
    "Dashboard": render_dashboard_page,
    "Campus Digital Twin": render_digital_twin_page,
    "Building Management": render_building_management_page,
    "Floor Management": render_floor_management_page,
    "Room Management": render_room_management_page,
    "Live Camera Monitoring": render_live_camera_page,
    "AI Occupancy Detection": render_ai_occupancy_page,
    "Timetable Management": render_timetable_page,
    "Device Inventory": render_device_inventory_page,
    "Energy-Waste Detection": render_waste_detection_page,
    "Alerts": render_alerts_page,
    "SMS Message Center": render_sms_center_page,
    "Shutdown Control": render_shutdown_control_page,
    "Analytics and Reports": render_analytics_reports_page,
    "User Management": render_user_management_page,
    "Settings": render_settings_page,
}

handler = PAGE_HANDLERS.get(st.session_state.page, render_dashboard_page)
handler()
