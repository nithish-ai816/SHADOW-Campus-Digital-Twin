"""
SHADOW - Professional Enterprise SaaS Theme & UI Components
Visual system: Deep Navy (#0F172A), Emerald Green (#059669 / #10B981),
Clean White (#FFFFFF), Light Slate Surface (#F8FAFC / #F1F5F9), Lucide SVG Icons.
"""

from __future__ import annotations

import base64
from pathlib import Path
import streamlit as st

from shadow_core.config import ASSETS_DIR

LOGO_PATH = ASSETS_DIR / "shadow_mark.png"


def get_logo_b64() -> str:
    if LOGO_PATH.exists():
        return base64.b64encode(LOGO_PATH.read_bytes()).decode("utf-8")
    return ""


# Crisp inline Lucide-style SVGs
LUCIDE_ICONS = {
    "dashboard": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="9"/><rect x="14" y="3" width="7" height="5"/><rect x="14" y="12" width="7" height="9"/><rect x="3" y="16" width="7" height="5"/></svg>',
    "twin": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2L2 7l10 5 10-5-10-5z"/><path d="M2 17l10 5 10-5"/><path d="M2 12l10 5 10-5"/></svg>',
    "building": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4"/><path d="M8 6h.01M16 6h.01M12 6h.01M12 10h.01M12 14h.01M16 10h.01M16 14h.01M8 10h.01M8 14h.01"/></svg>',
    "camera": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M23 7l-7 5 7 5V7z"/><rect x="1" y="5" width="15" height="14" rx="2" ry="2"/></svg>',
    "zap": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
    "bell": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg>',
    "sms": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>',
    "shield": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
    "users": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>',
}


def inject_saas_css() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

        html, body, .stApp {
            background-color: #F8FAFC !important;
            color: #0F172A !important;
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
        }
        [data-testid="stHeader"] {
            background: transparent !important;
            height: 0.5rem !important;
        }
        #MainMenu, footer, [data-testid="stToolbar"] { display: none !important; }
        .block-container {
            padding-top: 1.2rem !important;
            padding-bottom: 2.5rem !important;
            max-width: 1520px !important;
        }

        /* Sidebar Deep Navy Theme */
        section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #0F172A 0%, #0B1324 100%) !important;
            border-right: 1px solid #1E293B !important;
        }
        section[data-testid="stSidebar"] * {
            color: #E2E8F0;
        }
        section[data-testid="stSidebar"] div[data-testid="stButton"] > button {
            background: transparent !important;
            border: 1px solid transparent !important;
            color: #CBD5E1 !important;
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
            background: rgba(16, 185, 129, 0.14) !important;
            color: #FFFFFF !important;
            border-color: rgba(16, 185, 129, 0.35) !important;
        }
        section[data-testid="stSidebar"] div[data-testid="stButton"] > button[kind="primary"] {
            background: linear-gradient(135deg, #059669, #10B981) !important;
            color: #FFFFFF !important;
            font-weight: 600 !important;
            box-shadow: 0 4px 12px rgba(5, 150, 105, 0.35) !important;
        }

        /* Sidebar collapse/expand arrow visibility */
        [data-testid="stSidebarCollapsedControl"],
        [data-testid="collapsedControl"] {
            display: flex !important;
            visibility: visible !important;
            pointer-events: auto !important;
            background: #0F172A !important;
            border: 1.5px solid #10B981 !important;
            border-radius: 8px !important;
            color: #10B981 !important;
            z-index: 999999 !important;
        }

        /* SaaS Cards */
        .shadow-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 14px;
            padding: 18px 20px;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05), 0 6px 16px rgba(15, 23, 42, 0.03);
            transition: transform 0.18s ease, box-shadow 0.18s ease;
            margin-bottom: 12px;
        }
        .shadow-card:hover {
            transform: translateY(-2px);
            box-shadow: 0 8px 24px rgba(15, 23, 42, 0.08);
        }
        .kpi-title {
            font-size: 12px;
            font-weight: 600;
            color: #64748B;
            text-transform: uppercase;
            letter-spacing: 0.5px;
            display: flex;
            align-items: center;
            justify-content: space-between;
        }
        .kpi-val {
            font-size: 28px;
            font-weight: 800;
            color: #0F172A;
            margin-top: 6px;
            line-height: 1.15;
        }
        .kpi-sub {
            font-size: 11.5px;
            color: #64748B;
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
        .pill-green { background: #D1FAE5; color: #065F46; border: 1px solid #A7F3D0; }
        .pill-amber { background: #FEF3C7; color: #92400E; border: 1px solid #FDE68A; }
        .pill-red   { background: #FEE2E2; color: #991B1B; border: 1px solid #FECACA; }
        .pill-navy  { background: #E2E8F0; color: #1E293B; border: 1px solid #CBD5E1; }
        .pill-blue  { background: #DBEAFE; color: #1E40AF; border: 1px solid #BFDBFE; }

        /* Page Title Bar */
        .page-title {
            font-size: 24px;
            font-weight: 800;
            color: #0F172A;
            letter-spacing: -0.3px;
        }
        .page-sub {
            font-size: 13.5px;
            color: #64748B;
            margin-top: 2px;
            margin-bottom: 14px;
        }

        /* Main Action Buttons */
        .stMain div[data-testid="stButton"] > button[kind="primary"],
        .stMain div[data-testid="stFormSubmitButton"] > button {
            background: linear-gradient(135deg, #059669, #10B981) !important;
            color: #FFFFFF !important;
            border: none !important;
            border-radius: 10px !important;
            font-weight: 600 !important;
            box-shadow: 0 2px 8px rgba(5, 150, 105, 0.28) !important;
        }
        .stMain div[data-testid="stButton"] > button[kind="secondary"] {
            background: #FFFFFF !important;
            color: #0F172A !important;
            border: 1px solid #CBD5E1 !important;
            border-radius: 10px !important;
            font-weight: 600 !important;
        }
        .stMain div[data-testid="stButton"] > button[kind="secondary"]:hover {
            border-color: #059669 !important;
            color: #059669 !important;
            background: #ECFDF5 !important;
        }

        /* Top Header Card */
        .topbar-wrap {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 14px;
            padding: 12px 18px;
            margin-bottom: 16px;
            box-shadow: 0 1px 4px rgba(15, 23, 42, 0.04);
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(title: str, subtitle: str, badge_text: str = "") -> None:
    badge_html = f'&nbsp; <span class="pill pill-green">{badge_text}</span>' if badge_text else ""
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
        cls = "pill-navy"
    return f'<span class="pill {cls}">{status}</span>'
