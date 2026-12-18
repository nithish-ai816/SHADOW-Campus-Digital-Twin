"""
SHADOW - Campus Energy Digital Twin for Intelligent Energy Monitoring and Waste Detection
Tagline: "See the room. Understand the load. Detect the waste."

Main Streamlit Enterprise Application Entry Point.
Features full-screen opening splash screen, original SHADOW deep dark-blue palette,
17 integrated SaaS pages, SQLAlchemy SQLite backend, real OpenCV + YOLOv8n live camera,
timetable-aware waste detection, real Indian SMS API integration, and dry-run shutdown workflow.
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

for key, val in [("splash_done", False), ("logged_in", False), ("current_user", None), ("page", "Dashboard")]:
    if key not in st.session_state:
        st.session_state[key] = val

# 1. FULL-SCREEN OPENING SPLASH SCREEN (Original Dark-Blue Cybernetic Aesthetic)
if not st.session_state.splash_done and not st.session_state.logged_in:
    _logo_b64 = get_logo_b64()
    _logo_tag = (
        f'<img src="data:image/png;base64,{_logo_b64}" '
        f'style="width:165px;height:165px;object-fit:contain;margin:0 auto 24px;display:block;'
        f'filter:drop-shadow(0 0 42px rgba(84,214,232,0.6));" />'
        if _logo_b64
        else '<div style="font-size:110px;margin-bottom:20px;">⚡</div>'
    )
    st.markdown(
        f"""
        <style>
        html, body, .stApp {{ background: #03101e !important; overflow: hidden !important; }}
        .block-container {{ padding: 0 !important; max-width: 100% !important; }}
        [data-testid="stHeader"],[data-testid="stToolbar"],#MainMenu,footer,
        section[data-testid="stSidebar"],[data-testid="stSidebarCollapsedControl"],
        [data-testid="collapsedControl"] {{ display:none !important; }}
        @keyframes fadeInUp {{
            from {{ opacity:0; transform:translateY(36px); }}
            to   {{ opacity:1; transform:translateY(0); }}
        }}
        @keyframes pulseGlow {{
            0%,100% {{ box-shadow:0 0 22px rgba(84,214,232,0.3),0 0 60px rgba(84,214,232,0.12); }}
            50%      {{ box-shadow:0 0 42px rgba(84,214,232,0.75),0 0 100px rgba(84,214,232,0.3); }}
        }}
        .splash-bg {{
            position: fixed; inset: 0; z-index: 0;
            background: radial-gradient(ellipse at 50% 35%, #07223c 0%, #03101e 72%);
        }}
        .splash-grid {{
            position: fixed; inset: 0; z-index: 1;
            background-image:
                linear-gradient(rgba(84,214,232,0.045) 1px, transparent 1px),
                linear-gradient(90deg, rgba(84,214,232,0.045) 1px, transparent 1px);
            background-size: 60px 60px; pointer-events: none;
        }}
        .splash-center {{
            position: fixed; top: 48%; left: 50%;
            transform: translate(-50%, -52%);
            z-index: 10; text-align: center; width: 100%; padding: 0 24px;
            animation: fadeInUp 0.85s ease both;
        }}
        .splash-title {{
            font-size: 86px; font-weight: 900; letter-spacing: 18px;
            color: #f0f8ff; text-transform: uppercase;
            text-shadow: 0 0 70px rgba(84,214,232,0.45), 0 2px 4px rgba(0,0,0,0.9);
            line-height: 1;
        }}
        .splash-sub {{
            font-size: 14px; letter-spacing: 5px; color: #54d6e8;
            text-transform: uppercase; font-weight: 600; margin-top: 16px;
        }}
        .splash-tagline {{
            font-size: 15px; color: #9bbbd9; margin-top: 14px; letter-spacing: 0.6px;
        }}
        .splash-rule {{
            width: 120px; height: 2px;
            background: linear-gradient(90deg, transparent, #54d6e8, transparent);
            margin: 22px auto 0;
        }}
        .splash-version {{
            position: fixed; bottom: 28px; left: 40px; z-index: 20;
            font-size: 11px; color: #4e7291; letter-spacing: 1.5px; text-transform: uppercase;
        }}
        div[data-testid="stButton"] > button {{
            position: fixed !important; bottom: 44px !important; right: 52px !important;
            z-index: 9999 !important;
            background: rgba(4,22,40,0.90) !important; backdrop-filter: blur(8px) !important;
            border: 1.5px solid rgba(84,214,232,0.7) !important; border-radius: 50px !important;
            padding: 14px 34px !important;
            font-size: 13px !important; font-weight: 700 !important; letter-spacing: 3px !important;
            color: #54d6e8 !important; text-transform: uppercase !important;
            min-height: 52px !important; min-width: 230px !important;
            animation: pulseGlow 2.6s ease-in-out infinite !important;
        }}
        div[data-testid="stButton"] > button:hover {{
            background: rgba(84,214,232,0.2) !important;
            border-color: #54d6e8 !important; color: #FFFFFF !important;
        }}
        </style>
        <div class="splash-bg"></div>
        <div class="splash-grid"></div>
        <div class="splash-center">
            {_logo_tag}
            <div class="splash-title">SHADOW</div>
            <div class="splash-sub">Campus Energy Digital Twin</div>
            <div class="splash-tagline">"See the room. Understand the load. Detect the waste."</div>
            <div class="splash-rule"></div>
        </div>
        <div class="splash-version">SHADOW Digital Twin · Live YOLO + OpenCV · Real Indian SMS Integration</div>
        """,
        unsafe_allow_html=True,
    )
    if st.button("Enter SHADOW  ↓", key="splash_enter_btn", help="Proceed to SHADOW Sign In"):
        st.session_state.splash_done = True
        st.rerun()
    st.stop()

# 2. AUTHENTICATION GATE (LOGIN + ADD NEW USER)
if not st.session_state.logged_in or not st.session_state.current_user:
    render_login_page()
    st.stop()

# Active User Metadata & Live Telemetry Summary
user = st.session_state.current_user
cam_snap = get_camera_manager().get_snapshot()
sms_cfg = sms_service.get_configuration_status()
with get_session() as db:
    unread_count = db.query(Alert).filter_by(is_read=False).count()

# 3. SIDEBAR NAVIGATION (All 16 Authenticated Pages + Logout)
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
        f'<img src="data:image/png;base64,{logo_b64}" style="width:40px;height:40px;object-fit:contain;filter:drop-shadow(0 0 10px rgba(84,214,232,0.4));" />'
        if logo_b64
        else '<span style="font-size:28px;">⚡</span>'
    )
    st.markdown(
        f"""
        <div style="display:flex;align-items:center;gap:12px;padding:6px 4px 14px;border-bottom:1px solid #0d3a55;margin-bottom:12px;">
            {logo_html}
            <div>
                <div style="font-size:18px;font-weight:800;letter-spacing:1.4px;color:#f0f7ff;line-height:1.1;">SHADOW</div>
                <div style="font-size:10.5px;color:#54d6e8;font-weight:600;">Campus Energy Digital Twin</div>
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

    st.markdown("<hr style='border-color:#0d3a55;margin:14px 0 10px'>", unsafe_allow_html=True)
    st.caption("See the room. Understand the load. Detect the waste.")
    if st.button("🔴 Sign Out", key="sb_logout", use_container_width=True):
        log_activity(user["username"], "LOGOUT", user["username"], "User signed out", "SECURITY")
        st.session_state.logged_in = False
        st.session_state.current_user = None
        st.session_state.splash_done = False
        st.rerun()

# 4. TOP ENTERPRISE HEADER BAR (Original Dark-Blue Styling)
now_str = datetime.now().strftime("%A, %d %b %Y · %I:%M %p")
cam_stat = cam_snap["connection_status"]
sms_stat = "CONNECTED" if sms_cfg["configured"] else "NOT_CONFIGURED"

with st.container():
    st.markdown('<div class="topbar-wrap">', unsafe_allow_html=True)
    h1, h2, h3, h4, h5 = st.columns([2.0, 1.5, 0.85, 0.9, 0.85], gap="small", vertical_alignment="center")
    with h1:
        st.markdown(
            f'<div style="font-size:14.5px;font-weight:700;color:#f0f7ff">Welcome, {user["full_name"]} '
            f'<span class="pill pill-blue">{user["role"]}</span></div>'
            f'<div style="font-size:12px;color:#7fa3bf">{now_str}</div>',
            unsafe_allow_html=True,
        )
    with h2:
        st.markdown(
            f'<div style="font-size:11.5px;color:#cfe3f7">'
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
        if st.button("🔑 Password / Users", key="hdr_users", use_container_width=True):
            st.session_state.page = "User Management"
            st.rerun()
    with h5:
        if st.button("👤 Sign Out", key="hdr_logout", use_container_width=True):
            log_activity(user["username"], "LOGOUT", user["username"], "Header sign out", "SECURITY")
            st.session_state.logged_in = False
            st.session_state.current_user = None
            st.session_state.splash_done = False
            st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

# 5. PAGE ROUTING (ALL 16 AUTHENTICATED PAGES)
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
