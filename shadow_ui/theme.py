"""
SHADOW - Deep Dark Blue Enterprise SaaS Theme & UI Components
Visual system: Signature SHADOW Deep Dark Blue (#071629 / #041a2c / #091e32),
Electric Cyan (#54d6e8 / #0879ad), Emerald Status (#10B981), Crisp White/Ice Text (#eaf4ff).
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


LUCIDE_ICONS = {
    "dashboard": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="9"/><rect x="14" y="3" width="7" height="5"/><rect x="14" y="12" width="7" height="9"/><rect x="3" y="16" width="7" height="5"/></svg>',
    "camera": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M23 7l-7 5 7 5V7z"/><rect x="1" y="5" width="15" height="14" rx="2" ry="2"/></svg>',
    "zap": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
    "bell": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg>',
    "sms": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>',
}


def inject_saas_css() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

        html, body, .stApp {
            background-color: #071629 !important;
            color: #eaf4ff !important;
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
        }
        [data-testid="stHeader"] {
            background: transparent !important;
            height: 0.5rem !important;
        }
        #MainMenu, footer, [data-testid="stToolbar"] { display: none !important; }
        .block-container {
            padding-top: 1.0rem !important;
            padding-bottom: 2.2rem !important;
            padding-left: 2rem !important;
            padding-right: 2rem !important;
            max-width: 100% !important;
        }

        /* Sidebar Deep Dark Blue Theme */
        section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #041a2c 0%, #03111e 100%) !important;
            border-right: 1px solid #0d3a55 !important;
        }
        section[data-testid="stSidebar"] * {
            color: #cfe3f7;
        }
        section[data-testid="stSidebar"] div[data-testid="stButton"] > button {
            background: transparent !important;
            border: 1px solid transparent !important;
            color: #a9c4de !important;
            text-align: left !important;
            justify-content: flex-start !important;
            border-radius: 10px !important;
            padding: 0.48rem 0.75rem !important;
            font-size: 13.5px !important;
            font-weight: 500 !important;
            transition: all 0.18s ease !important;
            margin-bottom: 2px !important;
        }
        section[data-testid="stSidebar"] div[data-testid="stButton"] > button:hover {
            background: rgba(8, 121, 173, 0.22) !important;
            color: #FFFFFF !important;
            border-color: rgba(84, 214, 232, 0.4) !important;
        }
        section[data-testid="stSidebar"] div[data-testid="stButton"] > button[kind="primary"] {
            background: linear-gradient(135deg, #0879ad, #0da6d8) !important;
            color: #FFFFFF !important;
            font-weight: 600 !important;
            box-shadow: 0 4px 14px rgba(8, 121, 173, 0.45) !important;
        }

        /* Sidebar collapse/expand arrow visibility */
        [data-testid="stSidebarCollapsedControl"],
        [data-testid="collapsedControl"] {
            display: flex !important;
            visibility: visible !important;
            pointer-events: auto !important;
            background: #092138 !important;
            border: 1.5px solid #54d6e8 !important;
            border-radius: 8px !important;
            color: #54d6e8 !important;
            z-index: 999999 !important;
        }

        /* Dark Blue SaaS Cards */
        .shadow-card {
            background: linear-gradient(145deg, #091e32 0%, #0b233a 100%);
            border: 1px solid #163d5c;
            border-radius: 14px;
            padding: 18px 20px;
            box-shadow: 0 6px 20px rgba(0, 0, 0, 0.35);
            transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
            margin-bottom: 12px;
            color: #eaf4ff;
        }
        .shadow-card:hover {
            transform: translateY(-2px);
            border-color: #2980b9;
            box-shadow: 0 10px 26px rgba(8, 121, 173, 0.22);
        }
        .shadow-card b { color: #f0f7ff; }
        .kpi-title {
            font-size: 11.5px;
            font-weight: 600;
            color: #7fa3bf;
            text-transform: uppercase;
            letter-spacing: 0.6px;
            display: flex;
            align-items: center;
            justify-content: space-between;
        }
        .kpi-val {
            font-size: 28px;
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

        /* Page Title Bar */
        .page-title {
            font-size: 24px;
            font-weight: 800;
            color: #f0f7ff;
            letter-spacing: -0.3px;
        }
        .page-sub {
            font-size: 13.5px;
            color: #8da9c6;
            margin-top: 2px;
            margin-bottom: 14px;
        }

        /* Main Action Buttons (Zero white buttons) */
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
            background: #0b2238 !important;
            color: #dbeafe !important;
            border: 1px solid #1a476b !important;
            border-radius: 10px !important;
            font-weight: 600 !important;
        }
        .stMain div[data-testid="stButton"] > button[kind="secondary"]:hover {
            border-color: #54d6e8 !important;
            color: #FFFFFF !important;
            background: #103252 !important;
        }

        /* Form inputs dark blue polish */
        div[data-testid="stTextInput"] input,
        div[data-testid="stNumberInput"] input,
        div[data-testid="stTextArea"] textarea {
            background-color: #061829 !important;
            color: #eaf4ff !important;
            border: 1px solid #1a476b !important;
            border-radius: 8px !important;
        }
        div[data-testid="stSelectbox"] div[data-baseweb="select"] {
            background-color: #061829 !important;
            border-color: #1a476b !important;
        }

        /* Top Header Card */
        .topbar-wrap {
            background: linear-gradient(135deg, #091e32 0%, #0b243c 100%);
            border: 1px solid #163d5c;
            border-radius: 14px;
            padding: 12px 18px;
            margin-bottom: 16px;
            box-shadow: 0 4px 16px rgba(0, 0, 0, 0.28);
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
