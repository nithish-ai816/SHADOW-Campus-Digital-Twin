"""
SHADOW - Confirmed Black & Dark Navy-Blue Enterprise Theme
Palette: Midnight Black-Navy (#040d18), Sidebar Navy (#03111e), Card Navy (#081a2e),
Borders (#143d5d), Electric Cyan (#54d6e8 / #0879ad), Crisp Ice Text (#eaf4ff).
"""

from __future__ import annotations

import base64
import streamlit as st

from shadow_core.config import ASSETS_DIR

LOGO_PATH = ASSETS_DIR / "shadow_mark.png"


def get_logo_b64() -> str:
    if LOGO_PATH.exists():
        return base64.b64encode(LOGO_PATH.read_bytes()).decode("utf-8")
    return ""


def inject_saas_css() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

        @keyframes navSlideDown {
            from { opacity: 0; transform: translateY(-6px); }
            to   { opacity: 1; transform: translateY(0); }
        }

        html, body, .stApp {
            background: radial-gradient(circle at top left, #07192d 0%, #040d18 55%, #020810 100%) !important;
            color: #eaf4ff !important;
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
        }
        [data-testid="stHeader"] {
            background: transparent !important;
            height: 0.4rem !important;
        }
        #MainMenu, footer, [data-testid="stToolbar"] { display: none !important; }
        .block-container {
            padding-top: 0.9rem !important;
            padding-bottom: 2.2rem !important;
            padding-left: 1.8rem !important;
            padding-right: 1.8rem !important;
            max-width: 100% !important;
        }

        /* ── Compact Black & Dark Navy Sidebar ── */
        section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #03111e 0%, #020a14 100%) !important;
            border-right: 1px solid #0e3250 !important;
            min-width: 268px !important;
            max-width: 280px !important;
        }
        section[data-testid="stSidebar"] * {
            color: #cfe3f7;
        }
        section[data-testid="stSidebar"] .block-container {
            padding: 0.9rem 0.75rem !important;
        }

        /* Main 5 Parent Slot Buttons */
        section[data-testid="stSidebar"] div[data-testid="stButton"] > button {
            background: rgba(8, 26, 46, 0.55) !important;
            border: 1px solid #0f3250 !important;
            color: #dbeafe !important;
            text-align: left !important;
            justify-content: space-between !important;
            border-radius: 10px !important;
            padding: 0.54rem 0.85rem !important;
            font-size: 13.5px !important;
            font-weight: 600 !important;
            transition: all 0.2s ease !important;
            margin-bottom: 4px !important;
        }
        section[data-testid="stSidebar"] div[data-testid="stButton"] > button:hover {
            background: rgba(8, 121, 173, 0.24) !important;
            border-color: #54d6e8 !important;
            color: #FFFFFF !important;
        }
        section[data-testid="stSidebar"] div[data-testid="stButton"] > button[kind="primary"] {
            background: linear-gradient(135deg, #0879ad 0%, #0da2d6 100%) !important;
            border-color: #54d6e8 !important;
            color: #FFFFFF !important;
            font-weight: 700 !important;
            box-shadow: 0 4px 14px rgba(8, 121, 173, 0.42) !important;
        }

        /* Sub-menu container animation */
        .nav-sub-wrap {
            margin: 2px 0 8px 10px;
            padding-left: 10px;
            border-left: 2px solid #0e4a70;
            animation: navSlideDown 0.22s ease both;
        }
        .nav-sub-wrap div[data-testid="stButton"] > button {
            background: transparent !important;
            border: 1px solid transparent !important;
            font-size: 12.6px !important;
            font-weight: 500 !important;
            padding: 0.36rem 0.72rem !important;
            color: #9bc0e0 !important;
            margin-bottom: 2px !important;
        }
        .nav-sub-wrap div[data-testid="stButton"] > button:hover {
            background: rgba(84, 214, 232, 0.12) !important;
            border-color: rgba(84, 214, 232, 0.3) !important;
            color: #FFFFFF !important;
        }
        .nav-sub-wrap div[data-testid="stButton"] > button[kind="primary"] {
            background: rgba(8, 121, 173, 0.38) !important;
            border-left: 3px solid #54d6e8 !important;
            color: #FFFFFF !important;
            font-weight: 700 !important;
            box-shadow: none !important;
        }

        /* Collapse / Expand arrow toggle */
        [data-testid="stSidebarCollapsedControl"],
        [data-testid="collapsedControl"] {
            display: flex !important;
            visibility: visible !important;
            pointer-events: auto !important;
            background: #081a2e !important;
            border: 1.5px solid #54d6e8 !important;
            border-radius: 8px !important;
            color: #54d6e8 !important;
            z-index: 999999 !important;
        }

        /* Dark Navy Cards */
        .shadow-card {
            background: linear-gradient(145deg, #081a2e 0%, #0a2038 100%);
            border: 1px solid #143d5d;
            border-radius: 14px;
            padding: 18px 20px;
            box-shadow: 0 8px 24px rgba(0, 0, 0, 0.42);
            transition: transform 0.18s ease, border-color 0.18s ease;
            margin-bottom: 12px;
            color: #eaf4ff;
        }
        .shadow-card:hover {
            transform: translateY(-2px);
            border-color: #2980b9;
        }
        .shadow-card b { color: #f0f7ff; }
        .kpi-title {
            font-size: 11.5px;
            font-weight: 600;
            color: #7fa3bf;
            text-transform: uppercase;
            letter-spacing: 0.6px;
        }
        .kpi-val {
            font-size: 27px;
            font-weight: 800;
            color: #f0f7ff;
            margin-top: 6px;
            line-height: 1.15;
        }
        .kpi-sub {
            font-size: 11.5px;
            color: #8da9c6;
            margin-top: 6px;
        }

        /* Dropdown Panels (Notifications & Profile Menu matching screenshot) */
        .popup-panel {
            background: linear-gradient(145deg, #07182b 0%, #0a233d 100%);
            border: 1px solid #1b4d75;
            border-radius: 14px;
            padding: 16px 18px;
            box-shadow: 0 18px 40px rgba(0, 0, 0, 0.65);
            margin-bottom: 14px;
            animation: navSlideDown 0.18s ease both;
        }
        .notif-item {
            display: flex;
            align-items: flex-start;
            gap: 10px;
            padding: 8px 6px;
            border-bottom: 1px solid #103250;
            font-size: 12.5px;
        }
        .notif-dot {
            width: 9px;
            height: 9px;
            border-radius: 50%;
            margin-top: 4px;
            flex-shrink: 0;
        }

        /* Status Pills */
        .pill {
            display: inline-block;
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.3px;
        }
        .pill-green { background: rgba(16, 185, 129, 0.18); color: #34d399; border: 1px solid rgba(52, 211, 153, 0.45); }
        .pill-amber { background: rgba(245, 158, 11, 0.18); color: #fbbf24; border: 1px solid rgba(251, 191, 36, 0.45); }
        .pill-red   { background: rgba(239, 68, 68, 0.18); color: #f87171; border: 1px solid rgba(248, 113, 113, 0.45); }
        .pill-navy  { background: rgba(100, 116, 139, 0.22); color: #cbd5e1; border: 1px solid rgba(148, 163, 184, 0.35); }
        .pill-blue  { background: rgba(84, 214, 232, 0.16); color: #54d6e8; border: 1px solid rgba(84, 214, 232, 0.45); }

        .page-title {
            font-size: 22px;
            font-weight: 800;
            color: #f0f7ff;
            letter-spacing: -0.3px;
        }
        .page-sub {
            font-size: 13px;
            color: #8da9c6;
            margin-top: 2px;
            margin-bottom: 14px;
        }

        /* Main Buttons (Never white) */
        .stMain div[data-testid="stButton"] > button[kind="primary"],
        .stMain div[data-testid="stFormSubmitButton"] > button {
            background: linear-gradient(135deg, #0879ad, #0ca4d8) !important;
            color: #FFFFFF !important;
            border: none !important;
            border-radius: 10px !important;
            font-weight: 600 !important;
            box-shadow: 0 4px 12px rgba(8, 121, 173, 0.35) !important;
        }
        .stMain div[data-testid="stButton"] > button[kind="secondary"] {
            background: #081a2e !important;
            color: #dbeafe !important;
            border: 1px solid #143d5d !important;
            border-radius: 10px !important;
            font-weight: 600 !important;
        }
        .stMain div[data-testid="stButton"] > button[kind="secondary"]:hover {
            border-color: #54d6e8 !important;
            color: #FFFFFF !important;
            background: #0e2c4b !important;
        }

        /* Inputs dark navy styling */
        div[data-testid="stTextInput"] input,
        div[data-testid="stNumberInput"] input,
        div[data-testid="stTextArea"] textarea {
            background-color: #051322 !important;
            color: #eaf4ff !important;
            border: 1px solid #143d5d !important;
            border-radius: 8px !important;
        }
        div[data-testid="stSelectbox"] div[data-baseweb="select"] {
            background-color: #051322 !important;
            border-color: #143d5d !important;
        }

        /* Top Header Card */
        .topbar-wrap {
            background: linear-gradient(135deg, #071728 0%, #0a2038 100%);
            border: 1px solid #143d5d;
            border-radius: 14px;
            padding: 10px 16px;
            margin-bottom: 14px;
            box-shadow: 0 6px 18px rgba(0, 0, 0, 0.35);
        }
        .breadcrumb-txt {
            font-size: 11.5px;
            color: #54d6e8;
            font-weight: 600;
            letter-spacing: 0.3px;
        }
        .hdr-title-txt {
            font-size: 18px;
            font-weight: 800;
            color: #f0f7ff;
            line-height: 1.15;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(title: str, subtitle: str, badge_text: str = "") -> None:
    badge_html = f'&nbsp; <span class="pill pill-blue">{badge_text}</span>' if badge_text else ""
    st.markdown(
        f'<div class="page-title">{title}{badge_html}</div>'
        f'<div class="page-sub">{subtitle}</div>',
        unsafe_allow_html=True,
    )


def status_pill(status: str) -> str:
    s = (status or "").upper()
    if s in ("OCCUPIED", "CONNECTED", "DELIVERED", "SUBMITTED", "NORMAL", "ACTIVE", "EXECUTED_DRY_RUN"):
        cls = "pill-green"
    elif s in ("EMPTY_SCHEDULED", "WARNING", "PENDING", "COUNTDOWN", "EMPTY_MONITORING"):
        cls = "pill-amber"
    elif s in ("POTENTIAL_WASTE", "FAILED", "REJECTED", "UNAVAILABLE", "ERROR", "HIGH"):
        cls = "pill-red"
    else:
        cls = "pill-blue"
    return f'<span class="pill {cls}">{status}</span>'
