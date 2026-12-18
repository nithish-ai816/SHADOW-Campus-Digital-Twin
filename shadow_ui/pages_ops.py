"""
SHADOW - Operations, Energy-Waste Engine, Alerts, SMS Message Center,
Dry-Run Shutdown Control, Analytics & Settings Pages.
"""

from __future__ import annotations

import json
import os
import time
from datetime import date, datetime, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from shadow_core.camera_service import get_camera_manager
from shadow_core.database import (
    ActivityLog,
    Alert,
    Building,
    Camera,
    DeviceDetectionEvent,
    Floor,
    OccupancyEvent,
    Room,
    ShutdownRequest,
    SmsMessageLog,
    SmsRecipient,
    WasteEvent,
    create_db_backup,
    get_room_estimated_load,
    get_session,
    get_setting,
    set_setting,
)
from shadow_core.email_service import (
    ensure_local_receiver_running,
    get_local_received_emails,
    is_email_password_placeholder,
    is_local_receiver_online,
    load_email_config,
    save_email_config,
    send_real_email,
)
from shadow_core.shutdown_service import shutdown_service
from shadow_core.sms_service import (
    format_waste_alert_sms,
    get_provider_pricing_analysis,
    sms_service,
)
from shadow_core.waste_engine_db import waste_detector
from shadow_ui.auth_pages import has_permission
from shadow_ui.theme import render_page_header, status_pill
from test_suite import ShadowTestSuite


# =====================================================================
# 11. ENERGY-WASTE DETECTION PAGE
# =====================================================================
def render_waste_detection_page() -> None:
    render_page_header(
        "Energy-Waste Detection Engine",
        "Automated rule engine combining Camera AI occupancy, local-time Timetable, and inventory-estimated load: E_waste ≈ P_est × T.",
        badge_text="Core Intelligence",
    )

    st.info(
        "Formula: **E_waste ≈ P_est (kW) × T (hours)**. Example (Room 302 Demo): `2.4 kW × (18 / 60) h = 0.72 kWh`. "
        "This is an **estimated potential energy waste** value, not a physical utility meter reading."
    )

    with get_session() as db:
        rooms = db.query(Room).order_by(Room.room_number).all()
        buildings = {b.id: b for b in db.query(Building).all()}
        cameras = {c.room_id: c for c in db.query(Camera).all()}
        waste_events = db.query(WasteEvent).order_by(WasteEvent.detected_at.desc()).limit(25).all()
        r_map = {r.id: r.room_number for r in rooms}
        room_loads = {r.id: get_room_estimated_load(db, r.id) for r in rooms}

    c1, c2 = st.columns([1.2, 1.3], gap="medium")
    with c1:
        with st.container(border=True):
            st.markdown("#### ⚡ Run Waste Evaluation on Room")
            r_nums = [r.room_number for r in rooms]
            def_i = r_nums.index("302") if "302" in r_nums else 0
            sel_r = st.selectbox("Target Room", r_nums, index=def_i, key="wd_room_sel")
            use_live_cam = st.checkbox("Use Live Camera Manager State (if connected)", value=True, key="wd_use_cam")
            dur_override = st.number_input(
                "Simulated Empty Duration (min) — leave 0 to use real timer",
                min_value=0.0,
                max_value=240.0,
                value=18.0 if sel_r == "302" else 0.0,
                step=1.0,
                key="wd_dur_ov",
            )
            send_sms_now = st.checkbox("Trigger Real SMS Alert if Waste Threshold Exceeded", value=False, key="wd_trig_sms")
            mark_demo = st.checkbox("Tag Result as Demonstration Data", value=(sel_r == "302"), key="wd_is_demo")

            if st.button("▶ Execute Waste-Detection Algorithm", type="primary", use_container_width=True, key="wd_run_btn"):
                cam_snap = get_camera_manager().get_snapshot()
                if use_live_cam and cam_snap["room_number"] == sel_r and cam_snap["connection_status"] == "CONNECTED" and cam_snap["analysis"]:
                    cam_ok = True
                    occ_cnt = int(cam_snap["analysis"]["people_count"])
                else:
                    rm_db = next(r for r in rooms if r.room_number == sel_r)
                    cam_db = cameras.get(rm_db.id)
                    if mark_demo:
                        cam_ok = True
                        occ_cnt = 0
                    elif not cam_db or cam_db.connection_status in ("UNAVAILABLE", "ERROR"):
                        cam_ok = False
                        occ_cnt = None
                    else:
                        cam_ok = True
                        occ_cnt = rm_db.last_people_count

                res = waste_detector.evaluate_room(
                    room_number=sel_r,
                    camera_connected=cam_ok,
                    occupancy_count=occ_cnt,
                    trigger_sms=send_sms_now,
                    duration_override_min=dur_override if dur_override > 0 else None,
                    is_demonstration=mark_demo,
                )
                st.session_state.last_wd_result = res
                st.rerun()

    with c2:
        with st.container(border=True):
            st.markdown("#### 🔍 Algorithm Decision Output")
            res = st.session_state.get("last_wd_result")
            if res:
                st.markdown(f"**Room {res.get('room_number')} (Block {res.get('building_code')})** {status_pill(res.get('waste_status', ''))}", unsafe_allow_html=True)
                st.write(f"- **Occupancy:** `{res.get('occupancy_status')}` ({res.get('occupancy_count')} people)")
                tt = res.get("timetable", {})
                st.write(f"- **Timetable:** `{tt.get('status_label', 'No Class')}`")
                st.write(f"- **Configured Devices:** `{res.get('configured_devices', 0)}` · **Estimated Load:** `{res.get('estimated_load_kw', 0):.2f} kW`")
                st.write(f"- **Duration:** `{res.get('duration_minutes', 0):.1f} min` · **Est. Potential Waste:** `{res.get('estimated_waste_kwh', 0):.2f} kWh`")
                st.info(res.get("note", ""))
                if res.get("sms_results"):
                    st.json(res["sms_results"])
            else:
                st.caption("Select Room 302 (or any room) and click **Execute Waste-Detection Algorithm** to verify rules live.")

    st.markdown("#### 📊 Current Room Waste States")
    st.dataframe(
        pd.DataFrame([
            {
                "Room": r.room_number,
                "Block": buildings[r.building_id].code if r.building_id in buildings else "?",
                "Occupancy": f"{r.occupancy_status} ({r.last_people_count})",
                "Devices": room_loads[r.id][2],
                "Est. Load (kW)": room_loads[r.id][1],
                "Waste Status": r.waste_status,
                "Data Tag": "Demonstration" if r.is_demo_data else "Live/Operational",
            }
            for r in rooms
        ]),
        use_container_width=True,
        hide_index=True,
    )

    st.markdown("#### 📜 Persisted Waste Events History")
    if waste_events:
        st.dataframe(
            pd.DataFrame([
                {
                    "ID": w.id,
                    "Room": r_map.get(w.room_id, "?"),
                    "Occupancy": w.occupancy_count,
                    "Schedule": w.timetable_status,
                    "Load (kW)": w.estimated_load_kw,
                    "Duration (min)": w.duration_minutes,
                    "Est. Waste (kWh)": w.estimated_waste_kwh,
                    "Est. Cost (Rs.)": w.estimated_cost_inr,
                    "Status": w.status,
                    "Tag": "Demo" if w.is_demonstration else "Real",
                    "Detected At": w.detected_at.strftime("%Y-%m-%d %H:%M"),
                }
                for w in waste_events
            ]),
            use_container_width=True,
            hide_index=True,
        )


# =====================================================================
# 12. ALERTS PAGE
# =====================================================================
def render_alerts_page() -> None:
    render_page_header(
        "Alert Management Center",
        "Search, filter, inspect, mark read, and acknowledge potential energy waste alerts stored in SQLite.",
    )

    with get_session() as db:
        alerts = db.query(Alert).order_by(Alert.created_at.desc()).all()

    c1, c2, c3 = st.columns([1.8, 1.0, 1.0])
    with c1:
        q = st.text_input("Search alerts (room, ID, message)", placeholder="302 or ALT-", key="al_search")
    with c2:
        p_filt = st.selectbox("Priority", ["All", "Critical", "High", "Warning", "Info"], key="al_prio")
    with c3:
        ack_filt = st.selectbox("Status", ["All", "Unacknowledged", "Acknowledged"], key="al_ack")

    filtered = []
    for a in alerts:
        if q.strip() and q.strip().lower() not in f"{a.alert_code} {a.room_number} {a.message}".lower():
            continue
        if p_filt != "All" and a.priority != p_filt:
            continue
        if ack_filt == "Unacknowledged" and a.is_acknowledged:
            continue
        if ack_filt == "Acknowledged" and not a.is_acknowledged:
            continue
        filtered.append(a)

    if not filtered:
        st.success("No alerts match your current filters.")
        return

    for a in filtered:
        border = "#ff5269" if a.priority in ("Critical", "High") else "#ffbd4a"
        demo_badge = '<span class="pill pill-blue">DEMO DATA</span>' if a.is_demonstration else ""
        ack_badge = '<span class="pill pill-green">ACKNOWLEDGED</span>' if a.is_acknowledged else '<span class="pill pill-amber">ACTIVE / UNACK</span>'
        read_lbl = "Read" if a.is_read else "Unread"
        st.markdown(
            f'<div class="shadow-card" style="border-left:4px solid {border}">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px">'
            f'<div><b style="font-size:15px">{a.alert_code} · Block {a.building_code} Room {a.room_number}</b> '
            f'&nbsp;{status_pill(a.priority)} {ack_badge} {demo_badge}</div>'
            f'<div style="font-size:12px;color:#7fa3bf">{a.created_at.strftime("%Y-%m-%d %H:%M:%S")} · {read_lbl} · SMS: {status_pill(a.sms_status)}</div>'
            f'</div>'
            f'<div style="font-size:13px;color:#cfe3f7;margin:8px 0">{a.message}</div>'
            f'<div style="font-size:12px;color:#7fa3bf">'
            f'Occupancy: <b>{a.occupancy_count}</b> · Schedule: <b>{a.timetable_status}</b> · '
            f'Est. Load: <b>{a.estimated_load_kw:.2f} kW</b> · Duration: <b>{a.waste_duration_min:.0f} min</b> · '
            f'Est. Potential Waste: <b>{a.estimated_waste_kwh:.2f} kWh</b>'
            f'</div></div>',
            unsafe_allow_html=True,
        )
        b1, b2, b3 = st.columns([1, 1, 2])
        with b1:
            if not a.is_read and st.button("Mark as Read", key=f"al_rd_{a.id}", use_container_width=True):
                with get_session() as db:
                    row = db.get(Alert, a.id)
                    if row:
                        row.is_read = True
                st.rerun()
        with b2:
            if not a.is_acknowledged and st.button("Acknowledge Alert", key=f"al_ak_{a.id}", type="primary", use_container_width=True):
                with get_session() as db:
                    row = db.get(Alert, a.id)
                    if row:
                        row.is_read = True
                        row.is_acknowledged = True
                        row.acknowledged_by = st.session_state.current_user["username"]
                        row.acknowledged_at = datetime.now()
                st.rerun()


# =====================================================================
# 13. NOTIFICATIONS & MESSAGE CENTER (TWO OPTIONS: EMAIL & MOBILE SMS)
# =====================================================================
def render_sms_center_page() -> None:
    render_page_header(
        "Notifications & Message Transfer Center (SMS + Email)",
        "Dual-channel alert delivery: Option 1 (Real Mobile SMS via Fast2SMS / Twilio / MSG91) & Option 2 (Real Email via Gmail SMTP / Localhost 1025).",
        badge_text="SMS & Email Active",
    )

    cfg = sms_service.get_configuration_status()
    email_cfg = load_email_config()
    local_rx_online = is_local_receiver_online()

    with get_session() as db:
        recipients = db.query(SmsRecipient).order_by(SmsRecipient.id.asc()).all()
        logs = db.query(SmsMessageLog).order_by(SmsMessageLog.created_at.desc()).limit(50).all()
        email_logs = (
            db.query(ActivityLog)
            .filter(ActivityLog.action_type.in_(["EMAIL_SMTP_SENT", "EMAIL_LOCAL_SENT", "EMAIL_FAILED"]))
            .order_by(ActivityLog.created_at.desc())
            .limit(30)
            .all()
        )

    total_sent = len(logs)
    submitted_cnt = sum(1 for l in logs if l.delivery_status in ("SUBMITTED", "DELIVERED"))
    email_ok_cnt = sum(1 for e in email_logs if e.action_type in ("EMAIL_SMTP_SENT", "EMAIL_LOCAL_SENT"))
    failed_cnt = sum(1 for l in logs if l.delivery_status in ("FAILED", "REJECTED", "NOT_CONFIGURED"))

    # Top Summary Cards
    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        st.markdown(f'<div class="shadow-card"><div class="kpi-title">Option 1: Mobile SMS</div><div style="margin-top:8px;font-size:15px;font-weight:800">{cfg["provider"].upper()}</div><div style="margin-top:6px">{status_pill("CONNECTED" if cfg["configured"] else "NOT_CONFIGURED")}</div></div>', unsafe_allow_html=True)
    with c2:
        em_ready = bool(email_cfg.get("smtp_password") and email_cfg.get("smtp_password") != "your-app-password") or local_rx_online
        st.markdown(f'<div class="shadow-card"><div class="kpi-title">Option 2: Email Transfer</div><div style="margin-top:8px;font-size:15px;font-weight:800">{email_cfg["smtp_host"]}:{email_cfg["smtp_port"]}</div><div style="margin-top:6px">{status_pill("CONNECTED" if em_ready else "PENDING")}</div></div>', unsafe_allow_html=True)
    with c3:
        st.markdown(f'<div class="shadow-card"><div class="kpi-title">Messages Dispatched</div><div class="kpi-val" style="color:#35d69a">{submitted_cnt + email_ok_cnt}</div><div class="kpi-sub">SMS: {submitted_cnt}/{total_sent} · Email: {email_ok_cnt}</div></div>', unsafe_allow_html=True)
    with c4:
        st.markdown(f'<div class="shadow-card"><div class="kpi-title">Localhost Receiver (1025)</div><div style="margin-top:8px;font-size:15px;font-weight:800">127.0.0.1:1025</div><div style="margin-top:6px">{status_pill("CONNECTED" if local_rx_online else "DISCONNECTED")}</div></div>', unsafe_allow_html=True)

    # Top-level Channel Tabs: Email & SMS side-by-side
    ch_sms, ch_email, ch_history = st.tabs([
        "📱 Option 1: Mobile SMS Transfer",
        "📧 Option 2: Email Transfer (Gmail SMTP & Localhost)",
        "📜 Unified Delivery Audit History",
    ])

    # ── OPTION 1: MOBILE SMS ─────────────────────────────────────────
    with ch_sms:
        st.info(f"**SMS Credentials Status:** {cfg['details']} — API keys load from `.env` and are never committed to GitHub.")
        with st.expander("💰 Indian SMS API Cost & DLT Setup Guide (Maximum Budget: ₹250) — Review Before Paying", expanded=not cfg["configured"]):
            st.markdown(
                "SHADOW supports **Fast2SMS (India)** and **Twilio (India/Global)** via `.env`. "
                "**No automatic payment or recharge is performed by SHADOW.**"
            )
            st.dataframe(pd.DataFrame(get_provider_pricing_analysis()), use_container_width=True, hide_index=True)

        tab_dispatch, tab_rec = st.tabs(["📤 Send & Test Real SMS", "👥 Recipient Mobile Numbers"])
        with tab_dispatch:
            col_left, col_right = st.columns([1.2, 1.0], gap="medium")
            with col_left:
                with st.container(border=True):
                    st.markdown("#### Live SMS Gateway Actions")
                    active_recs = [r for r in recipients if r.is_active]
                    rec_choices = [f"{r.name} ({r.mobile_number})" for r in active_recs]
                    custom_num = st.text_input(
                        "Target Indian Mobile Number (10-digit or +91XXXXXXXXXX)",
                        value=active_recs[0].mobile_number if active_recs else os.getenv("SHADOW_DEFAULT_ALERT_MOBILE", ""),
                        key="sms_target_num",
                    )
                    if rec_choices:
                        sel_rec = st.selectbox("Or Quick-Select Saved Recipient", ["Use number above"] + rec_choices, key="sms_quick_rec")
                        if sel_rec != "Use number above":
                            custom_num = sel_rec.split("(")[-1].rstrip(")")

                    custom_msg = st.text_area(
                        "Custom Test SMS Body",
                        value="SHADOW TEST: Campus Energy Digital Twin SMS link verified.",
                        height=90,
                        key="sms_custom_body",
                    )

                    b1, b2, b3 = st.columns(3, gap="small")
                    with b1:
                        if st.button("🔌 TEST SMS CONNECTION", use_container_width=True, key="btn_test_sms_conn"):
                            with st.spinner("Contacting SMS provider API..."):
                                st.session_state.last_sms_resp = sms_service.test_connection()
                    with b2:
                        if st.button("📱 SEND TEST SMS", type="primary", use_container_width=True, key="btn_send_test_sms"):
                            with st.spinner("Dispatching real test SMS..."):
                                st.session_state.last_sms_resp = sms_service.send_sms(
                                    recipient_number=custom_num,
                                    message_body=custom_msg,
                                    message_type="TEST",
                                    room_number="TEST",
                                )
                    with b3:
                        if st.button("🚨 SEND ROOM 302 DEMO ALERT", use_container_width=True, key="btn_send_302_sms"):
                            demo_body = format_waste_alert_sms(
                                block_code="A",
                                room_number="302",
                                occupancy=0,
                                schedule_status="No Class",
                                estimated_load_kw=2.4,
                                duration_min=18.0,
                                estimated_waste_kwh=0.72,
                            )
                            with st.spinner("Dispatching Room 302 alert SMS..."):
                                st.session_state.last_sms_resp = sms_service.send_sms(
                                    recipient_number=custom_num,
                                    message_body=demo_body,
                                    message_type="DEMO_ALERT",
                                    room_number="302",
                                )

            with col_right:
                with st.container(border=True):
                    st.markdown("#### 📡 Actual SMS Provider API Response")
                    last_resp = st.session_state.get("last_sms_resp")
                    if last_resp:
                        if last_resp.get("ok"):
                            st.success(f"Gateway Accepted ({last_resp.get('status') or last_resp.get('status_label')}) | ID: {last_resp.get('provider_message_id', 'N/A')}")
                        else:
                            st.error(f"Provider Response: {last_resp.get('status') or last_resp.get('status_label')} — {last_resp.get('error') or last_resp.get('message')}")
                        st.json(last_resp)
                    else:
                        st.caption("Click any SMS button to view the real HTTP response from the provider.")

        with tab_rec:
            if recipients:
                st.dataframe(
                    pd.DataFrame([
                        {
                            "ID": r.id,
                            "Name": r.name,
                            "Role": r.role,
                            "Mobile": r.mobile_number,
                            "Building Scope": r.building_scope,
                            "Active": "Yes" if r.is_active else "No",
                        }
                        for r in recipients
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )
            c_a, c_b = st.columns(2, gap="medium")
            with c_a:
                with st.form("sms_add_rec"):
                    st.markdown("##### ➕ Add SMS Recipient")
                    rn = st.text_input("Recipient Name", placeholder="Dr. S. Kumar")
                    rr = st.text_input("Role", value="Faculty Advisor")
                    rm = st.text_input("Mobile Number (+91 or 10-digit)", placeholder="+919876543210")
                    rs = st.selectbox("Building Scope", ["ALL", "A", "B", "C"])
                    if st.form_submit_button("Save Recipient", use_container_width=True):
                        if rn.strip() and rm.strip():
                            with get_session() as db:
                                db.add(SmsRecipient(name=rn.strip(), role=rr.strip(), mobile_number=rm.strip(), building_scope=rs, is_active=True))
                            st.success("Recipient saved.")
                            st.rerun()
            with c_b:
                if recipients:
                    st.markdown("##### ✏️ Toggle / Remove Recipient")
                    r_opts = {f"ID {r.id}: {r.name} ({r.mobile_number})": r.id for r in recipients}
                    sel_rec_del = st.selectbox("Select Recipient", list(r_opts.keys()), key="sms_rec_manage")
                    rid_sel = r_opts[sel_rec_del]
                    b1, b2 = st.columns(2)
                    with b1:
                        if st.button("Toggle Active", use_container_width=True, key="sms_rec_tog"):
                            with get_session() as db:
                                row = db.get(SmsRecipient, rid_sel)
                                if row:
                                    row.is_active = not row.is_active
                            st.rerun()
                    with b2:
                        if st.button("Remove Recipient", type="primary", use_container_width=True, key="sms_rec_rm"):
                            with get_session() as db:
                                row = db.get(SmsRecipient, rid_sel)
                                if row:
                                    db.delete(row)
                            st.rerun()

    # ── OPTION 2: EMAIL NOTIFICATION TRANSFER ─────────────────────────
    with ch_email:
        pw_missing = is_email_password_placeholder(str(email_cfg.get("smtp_password", "")))
        if pw_missing:
            st.warning(
                "Live Gmail SMTP App Password is still set to placeholder (`your-app-password`). "
                "Open **Configure Gmail / SMTP Credentials** below to enter your 16-char Google App Password, "
                "or switch route to **Offline Localhost Receiver (127.0.0.1:1025)** and click **Start Offline Test Receiver**."
            )

        with st.expander("🔑 Configure Gmail / SMTP Credentials (Saved locally to .streamlit/secrets.toml)", expanded=pw_missing):
            with st.form("email_cfg_form"):
                eh = st.text_input("SMTP Host", value=str(email_cfg.get("smtp_host", "smtp.gmail.com")))
                ep = st.number_input("SMTP Port (465 SSL / 587 TLS / 1025 Local)", value=int(email_cfg.get("smtp_port", 465)), step=1)
                eu = st.text_input("SMTP / Gmail Username", value=str(email_cfg.get("smtp_username", "")), placeholder="yourname@gmail.com")
                epw = st.text_input(
                    "16-char Google App Password",
                    value="" if pw_missing else str(email_cfg.get("smtp_password", "")),
                    type="password",
                    placeholder="Paste 16-char Google App Password (myaccount.google.com/apppasswords)",
                )
                es = st.text_input("Sender Email", value=str(email_cfg.get("sender_email", "")))
                er = st.text_input("Default Test Recipient Email", value=str(email_cfg.get("test_recipient", "")))
                if st.form_submit_button("💾 Save Email Credentials", use_container_width=True):
                    if not epw.strip() and "gmail" in eh.lower():
                        st.error("Please enter your 16-character Google App Password (regular Gmail password is rejected by Google SMTP).")
                    else:
                        save_email_config(eh, int(ep), eu, epw, es or eu, er or eu)
                        st.success("Email SMTP settings saved locally to `.streamlit/secrets.toml`.")
                        st.rerun()

        em_c1, em_c2 = st.columns([1.25, 1.0], gap="medium")
        with em_c1:
            with st.container(border=True):
                st.markdown("#### ✉️ Dispatch Email Alert")
                em_channel = st.radio(
                    "Email Delivery Route",
                    ["Live Gmail / SMTP Server", "Offline Localhost Receiver (127.0.0.1:1025)"],
                    horizontal=True,
                    key="em_route_radio",
                )
                em_to = st.text_input("Recipient Email Address", value=str(email_cfg.get("test_recipient", "")), placeholder="faculty@campus.edu", key="em_to_input")
                em_sub = st.text_input("Subject", value="SHADOW ALERT — Block A Room 302 Potential Energy Waste (0.72 kWh)", key="em_sub_input")
                em_body = st.text_area(
                    "Message Body",
                    value=format_waste_alert_sms("A", "302", 0, "No Class", 2.4, 18.0, 0.72),
                    height=155,
                    key="em_body_input",
                )

                def _dispatch_email(sub_txt: str, body_txt: str) -> dict:
                    use_local = "Offline" in em_channel
                    return send_real_email(
                        smtp_host="127.0.0.1" if use_local else str(email_cfg.get("smtp_host", "smtp.gmail.com")),
                        smtp_port=1025 if use_local else int(email_cfg.get("smtp_port", 587)),
                        smtp_user="" if use_local else str(email_cfg.get("smtp_username", "")),
                        smtp_pass="" if use_local else str(email_cfg.get("smtp_password", "")),
                        sender=str(email_cfg.get("sender_email") or ("shadow@campus.local" if use_local else "")),
                        recipient=em_to.strip(),
                        subject=sub_txt,
                        body=body_txt,
                        actor=st.session_state.current_user["username"],
                    )

                b_em_test, b_em_send = st.columns(2, gap="small")
                with b_em_test:
                    if st.button("✉️ Send Test Email", use_container_width=True, key="em_test_btn"):
                        st.session_state.last_email_resp = _dispatch_email(
                            "SHADOW Test Email — Real SMTP Verification",
                            (
                                f"SHADOW Campus Energy Digital Twin\n"
                                f"Test Email verified at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}.\n"
                                f"Route: {em_channel}\n"
                                f"Recipient: {em_to.strip()}\n"
                                "Status: Real backend SMTP dispatch."
                            ),
                        )
                with b_em_send:
                    if st.button("🚀 Send Email Notification Now", type="primary", use_container_width=True, key="em_send_btn"):
                        st.session_state.last_email_resp = _dispatch_email(em_sub.strip(), em_body)

        with em_c2:
            with st.container(border=True):
                st.markdown("#### 📬 Email Delivery Receipt & Status")
                last_em = st.session_state.get("last_email_resp")
                if last_em:
                    if last_em.get("ok"):
                        st.success(f"Email Delivered via {last_em['mode']} to {last_em['recipient']} in {last_em['latency_ms']} ms")
                    else:
                        st.error(f"Email Delivery Failed: {last_em.get('error')}")
                    st.json(last_em)
                else:
                    st.caption("Select Gmail SMTP or Offline Localhost (1025) and click Send to view live SMTP protocol status.")
                if not local_rx_online:
                    st.warning("Offline Localhost Receiver (127.0.0.1:1025) is currently OFF.")
                    if st.button("▶ Start Offline Test Receiver (127.0.0.1:1025)", key="em_start_local_rx", use_container_width=True):
                        ok_rx, msg_rx = ensure_local_receiver_running()
                        if ok_rx:
                            st.success(msg_rx)
                            st.rerun()
                        else:
                            st.error(msg_rx)
                else:
                    st.success("Offline Localhost Receiver (127.0.0.1:1025) is ONLINE.")
                    cap_msgs = get_local_received_emails()
                    if cap_msgs:
                        with st.expander(f"📨 Captured Local Emails ({len(cap_msgs)})", expanded=False):
                            for item in cap_msgs[:3]:
                                st.text(f"[{item['timestamp']}]\n{item['raw'][:450]}")

    # ── COMBINED HISTORY ─────────────────────────────────────────────
    with ch_history:
        st.markdown("#### 📱 Mobile SMS Audit History")
        if logs:
            st.dataframe(
                pd.DataFrame([
                    {
                        "ID": l.id,
                        "Time": l.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                        "Type": l.message_type,
                        "Room": l.room_number or "—",
                        "Mobile": l.recipient_number,
                        "Provider": l.provider_name,
                        "Provider Msg ID": l.provider_message_id or "—",
                        "Status": l.delivery_status,
                        "Error": l.error_detail[:80] if l.error_detail else "—",
                    }
                    for l in logs
                ]),
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("No SMS messages logged yet.")

        st.markdown("#### 📧 Email Transfer Audit History")
        if email_logs:
            st.dataframe(
                pd.DataFrame([
                    {
                        "ID": e.id,
                        "Time": e.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                        "Action": e.action_type,
                        "Recipient": e.target_entity,
                        "Detail": e.detail,
                        "Level": e.level,
                    }
                    for e in email_logs
                ]),
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("No email notifications logged yet.")


# =====================================================================
# 14. SHUTDOWN CONTROL (DRY-RUN SIMULATION + SAFETY INTERLOCKS)
# =====================================================================
def render_shutdown_control_page() -> None:
    render_page_header(
        "Authorized Shutdown Control (Dry-Run Simulation)",
        "Safe cyber-physical workflow: Potential waste -> Review -> Safety Check -> Countdown -> Cancellation / Dry-Run Command.",
        badge_text="Dry-Run Mode Active",
    )

    st.warning(
        "**SAFETY INTERLOCK ACTIVE — DRY-RUN SIMULATION MODE:** Camera detection alone never triggers physical shutdown. "
        "No live mains electrical circuits are operated. Life-safety circuits (`C0_EMERGENCY_LIGHTS`, `C9_FIRE_ALARM`) are hard-locked."
    )

    with get_session() as db:
        rooms = db.query(Room).order_by(Room.room_number).all()
        reqs = db.query(ShutdownRequest).order_by(ShutdownRequest.created_at.desc()).limit(20).all()

    c1, c2 = st.columns([1.1, 1.3], gap="medium")
    with c1:
        with st.container(border=True):
            st.markdown("#### 🛡️ Step 1: Authorized Review & Safety Check")
            r_nums = [r.room_number for r in rooms]
            def_i = r_nums.index("302") if "302" in r_nums else 0
            sel_r = st.selectbox("Select Room for Dry-Run Workflow", r_nums, index=def_i, key="shd_room")
            rm = next(r for r in rooms if r.room_number == sel_r)
            cd_sec = int(float(get_setting("countdown_seconds", "60")))

            st.write(f"- **Current Occupancy Status:** `{rm.occupancy_status}` ({rm.last_people_count} people)")
            st.write(f"- **Current Waste Status:** `{rm.waste_status}`")
            st.write(f"- **Safety Countdown Window:** `{cd_sec} seconds`")

            if st.button("🚀 Initiate Authorized Countdown (Dry-Run)", type="primary", use_container_width=True, key="shd_init_btn"):
                res = shutdown_service.initiate_request(
                    room_number=sel_r,
                    initiator=st.session_state.current_user["username"],
                    countdown_seconds=cd_sec,
                )
                if res["ok"]:
                    st.success(f"Armed Dry-Run Request `{res['request_code']}` ({cd_sec}s countdown).")
                    st.rerun()
                else:
                    st.error(res["error"])

    with c2:
        with st.container(border=True):
            st.markdown("#### ⏱️ Step 2: Active Countdown & Cancellation Control")
            active_reqs = [rq for rq in reqs if rq.status in ("COUNTDOWN", "PENDING")]
            if not active_reqs:
                st.info("No active shutdown countdowns running.")
            else:
                for arq in active_reqs:
                    st.markdown(
                        f"**{arq.request_code}** — Room **{arq.room_number}** | State: `{arq.workflow_state}` | Initiator: `{arq.initiator}`"
                    )
                    b1, b2 = st.columns(2)
                    with b1:
                        if st.button(f"🛑 Cancel Shutdown ({arq.room_number})", key=f"shd_can_{arq.id}", use_container_width=True):
                            shutdown_service.cancel_request(arq.id, actor=st.session_state.current_user["username"])
                            st.success("Shutdown safely cancelled.")
                            st.rerun()
                    with b2:
                        if st.button(f"⚡ Execute Dry-Run Adapter ({arq.room_number})", key=f"shd_exe_{arq.id}", type="primary", use_container_width=True):
                            ex_res = shutdown_service.execute_dry_run(arq.id, actor=st.session_state.current_user["username"])
                            if ex_res["ok"]:
                                st.success(f"Dry-Run ACK Confirmed for {ex_res['request_code']} (Safety circuits remained CLOSED/ENERGIZED).")
                                st.session_state.last_shd_ack = ex_res
                            else:
                                st.error(ex_res.get("error", "Execution aborted."))
                            st.rerun()

            if st.session_state.get("last_shd_ack"):
                with st.expander("Inspect Last HMAC-SHA256 Dry-Run Packet & ACK"):
                    st.json(st.session_state["last_shd_ack"])

    st.markdown("#### 📜 Shutdown Command & Simulation History (SQLite)")
    if reqs:
        st.dataframe(
            pd.DataFrame([
                {
                    "Request ID": r.request_code,
                    "Room": r.room_number,
                    "Status": r.status,
                    "Workflow State": r.workflow_state,
                    "Safety Passed": "Yes" if r.safety_check_passed else "No",
                    "Dry-Run": "Yes" if r.is_dry_run else "No",
                    "Initiator": r.initiator,
                    "Created": r.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                }
                for r in reqs
            ]),
            use_container_width=True,
            hide_index=True,
        )


# =====================================================================
# 15. ENERGY ANALYSIS, ENERGY REPORTS & ENERGY SCORE
# =====================================================================
def render_energy_analysis_page() -> None:
    render_page_header(
        "Energy Analysis",
        "Database-backed analytics across campus buildings, rooms, estimated connected loads, and potential waste trends.",
        badge_text="Energy Management",
    )

    with get_session() as db:
        buildings = {b.id: b for b in db.query(Building).all()}
        rooms = db.query(Room).order_by(Room.room_number).all()
        r_map = {r.id: r for r in rooms}
        waste_events = db.query(WasteEvent).order_by(WasteEvent.detected_at.asc()).all()
        room_loads = {r.id: get_room_estimated_load(db, r.id) for r in rooms}

    c1, c2 = st.columns(2, gap="medium")
    with c1:
        st.markdown("##### Building-wise Estimated Connected Load (kW)")
        b_totals = {}
        for r in rooms:
            bcode = buildings[r.building_id].code if r.building_id in buildings else "?"
            b_totals[f"Block {bcode}"] = b_totals.get(f"Block {bcode}", 0.0) + room_loads[r.id][1]
        fig_b = go.Figure(data=[go.Bar(x=list(b_totals.keys()), y=list(b_totals.values()), marker_color="#35d69a")])
        fig_b.update_layout(
            height=300,
            paper_bgcolor="#081a2e",
            plot_bgcolor="#040d18",
            font=dict(color="#cfe3f7"),
            yaxis=dict(title="Est. Load (kW)", gridcolor="#143d5d"),
        )
        st.plotly_chart(fig_b, use_container_width=True, config={"displayModeBar": False})

    with c2:
        st.markdown("##### Room-wise Potential Waste Comparison (kWh)")
        w_by_room = {}
        for w in waste_events:
            rnum = r_map[w.room_id].room_number if w.room_id in r_map else "?"
            w_by_room[rnum] = w_by_room.get(rnum, 0.0) + w.estimated_waste_kwh
        if w_by_room:
            fig_w = go.Figure(data=[go.Bar(x=list(w_by_room.keys()), y=list(w_by_room.values()), marker_color="#ff5269")])
            fig_w.update_layout(
                height=300,
                paper_bgcolor="#081a2e",
                plot_bgcolor="#040d18",
                font=dict(color="#cfe3f7"),
                yaxis=dict(title="Est. Waste (kWh)", gridcolor="#143d5d"),
            )
            st.plotly_chart(fig_w, use_container_width=True, config={"displayModeBar": False})
        else:
            st.info("No waste events logged yet for comparison chart.")

    st.markdown("##### Potential Waste Timeline (Historical Events)")
    if waste_events:
        w_df = pd.DataFrame([
            {"Date": w.detected_at.strftime("%Y-%m-%d %H:%M"), "Est Waste (kWh)": w.estimated_waste_kwh}
            for w in waste_events
        ])
        fig_t = go.Figure(
            data=[
                go.Scatter(
                    x=w_df["Date"],
                    y=w_df["Est Waste (kWh)"],
                    mode="lines+markers",
                    line=dict(color="#54d6e8", width=2.5),
                    fill="tozeroy",
                    fillcolor="rgba(84, 214, 232, 0.14)",
                )
            ]
        )
        fig_t.update_layout(
            height=280,
            paper_bgcolor="#081a2e",
            plot_bgcolor="#040d18",
            font=dict(color="#cfe3f7"),
            yaxis=dict(title="Est. Potential Waste (kWh)", gridcolor="#143d5d"),
        )
        st.plotly_chart(fig_t, use_container_width=True, config={"displayModeBar": False})


def render_energy_reports_page() -> None:
    render_page_header(
        "Energy Reports & CSV Exports",
        "Download Excel-ready CSV reports from actual SQLite database records with date, building, floor, and room filters.",
        badge_text="Audit Ready",
    )

    with get_session() as db:
        buildings = {b.id: b for b in db.query(Building).order_by(Building.code).all()}
        floors = {f.id: f for f in db.query(Floor).order_by(Floor.floor_number).all()}
        rooms = db.query(Room).order_by(Room.room_number).all()
        r_map = {r.id: r for r in rooms}
        waste_events = db.query(WasteEvent).order_by(WasteEvent.detected_at.desc()).all()
        occ_events = db.query(OccupancyEvent).order_by(OccupancyEvent.detected_at.desc()).all()
        dev_events = db.query(DeviceDetectionEvent).order_by(DeviceDetectionEvent.detected_at.desc()).all()
        alerts_all = db.query(Alert).order_by(Alert.created_at.desc()).all()
        sms_logs = db.query(SmsMessageLog).order_by(SmsMessageLog.created_at.desc()).all()
        email_logs = (
            db.query(ActivityLog)
            .filter(ActivityLog.action_type.in_(["EMAIL_LOCAL_SENT", "EMAIL_SMTP_SENT", "EMAIL_FAILED"]))
            .order_by(ActivityLog.created_at.desc())
            .all()
        )
        room_loads = {r.id: get_room_estimated_load(db, r.id) for r in rooms}

    today_d = date.today()
    with st.container(border=True):
        fc1, fc2, fc3, fc4, fc5 = st.columns(5, gap="small")
        with fc1:
            start_d = st.date_input("From Date", value=today_d - timedelta(days=30), key="rep_start_d")
        with fc2:
            end_d = st.date_input("To Date", value=today_d, key="rep_end_d")
        with fc3:
            b_opts = ["All"] + [f"Block {b.code}" for b in buildings.values()]
            sel_b = st.selectbox("Building", b_opts, key="rep_b_filt")
        with fc4:
            fl_nums = sorted({f.floor_number for f in floors.values()})
            sel_fl = st.selectbox("Floor", ["All"] + [f"Floor {n}" for n in fl_nums], key="rep_fl_filt")
        with fc5:
            sel_rm = st.selectbox("Room", ["All"] + [r.room_number for r in rooms], key="rep_rm_filt")

    period_lbl = f"{start_d.isoformat()} to {end_d.isoformat()}"

    def _room_matches(r_obj) -> bool:
        if not r_obj:
            return sel_b == "All" and sel_fl == "All" and sel_rm == "All"
        if sel_b != "All":
            bcode = buildings[r_obj.building_id].code if r_obj.building_id in buildings else ""
            if f"Block {bcode}" != sel_b:
                return False
        if sel_fl != "All":
            fnum = floors[r_obj.floor_id].floor_number if r_obj.floor_id in floors else -1
            if f"Floor {fnum}" != sel_fl:
                return False
        if sel_rm != "All" and r_obj.room_number != sel_rm:
            return False
        return True

    def _in_range(dt_val: datetime) -> bool:
        d = dt_val.date()
        return start_d <= d <= end_d

    def _csv_bytes(df_in: pd.DataFrame) -> bytes:
        return df_in.to_csv(index=False).encode("utf-8-sig")

    filtered_rooms = [r for r in rooms if _room_matches(r)]
    filtered_waste = [w for w in waste_events if _in_range(w.detected_at) and _room_matches(r_map.get(w.room_id))]
    filtered_occ = [e for e in occ_events if _in_range(e.detected_at) and _room_matches(r_map.get(e.room_id))]
    filtered_dev = [d for d in dev_events if _in_range(d.detected_at) and _room_matches(r_map.get(d.room_id))]
    filtered_alerts = [a for a in alerts_all if _in_range(a.created_at) and _room_matches(r_map.get(a.room_id))]

    waste_df = pd.DataFrame([
        {
            "Report_Period": period_lbl,
            "Timestamp": w.detected_at.strftime("%Y-%m-%d %H:%M:%S"),
            "Building": f"Block {buildings[r_map[w.room_id].building_id].code}" if w.room_id in r_map and r_map[w.room_id].building_id in buildings else "?",
            "Floor": floors[r_map[w.room_id].floor_id].floor_number if w.room_id in r_map and r_map[w.room_id].floor_id in floors else "?",
            "Room": r_map[w.room_id].room_number if w.room_id in r_map else "?",
            "Schedule_Status": w.timetable_status,
            "Est_Load_kW (Estimated)": w.estimated_load_kw,
            "Duration_Min": w.duration_minutes,
            "Est_Waste_kWh (Estimated)": w.estimated_waste_kwh,
            "Est_Cost_INR (Estimated)": w.estimated_cost_inr,
            "Status": w.status,
            "Data_Type": "Demonstration" if w.is_demonstration else "Live/Operational",
        }
        for w in filtered_waste
    ])

    rooms_df = pd.DataFrame([
        {
            "Report_Period": period_lbl,
            "Updated_At": r.updated_at.strftime("%Y-%m-%d %H:%M:%S"),
            "Building": f"Block {buildings[r.building_id].code}" if r.building_id in buildings else "?",
            "Floor": floors[r.floor_id].floor_number if r.floor_id in floors else "?",
            "Room": r.room_number,
            "Room_Name": r.room_name,
            "Occupancy_Status": r.occupancy_status,
            "Last_People_Count": r.last_people_count,
            "Configured_Devices": room_loads[r.id][2],
            "Est_Load_kW (Estimated)": room_loads[r.id][1],
            "Active_Est_Waste_kWh (Estimated)": round(sum(w.estimated_waste_kwh for w in filtered_waste if w.room_id == r.id and w.status == "ACTIVE"), 3),
            "Waste_Status": r.waste_status,
            "Dataset": "Demo" if r.is_demo_data else "Live",
        }
        for r in filtered_rooms
    ])

    dev_df = pd.DataFrame([
        {
            "Report_Period": period_lbl,
            "Timestamp": d.detected_at.strftime("%Y-%m-%d %H:%M:%S"),
            "Building": f"Block {buildings[r_map[d.room_id].building_id].code}" if d.room_id in r_map and r_map[d.room_id].building_id in buildings else "?",
            "Floor": floors[r_map[d.room_id].floor_id].floor_number if d.room_id in r_map and r_map[d.room_id].floor_id in floors else "?",
            "Room": r_map[d.room_id].room_number if d.room_id in r_map else "?",
            "Total_Detected_Devices": d.total_detected,
            "Counts_By_Category": d.counts_json,
            "Operating_State_Summary": d.state_json,
            "Avg_Confidence": d.avg_confidence,
            "Model": d.model_used,
            "Mode": "Demo" if d.is_demonstration else "Live",
        }
        for d in filtered_dev
    ])

    occ_df = pd.DataFrame([
        {
            "Report_Period": period_lbl,
            "Timestamp": e.detected_at.strftime("%Y-%m-%d %H:%M:%S"),
            "Building": f"Block {buildings[r_map[e.room_id].building_id].code}" if e.room_id in r_map and r_map[e.room_id].building_id in buildings else "?",
            "Floor": floors[r_map[e.room_id].floor_id].floor_number if e.room_id in r_map and r_map[e.room_id].floor_id in floors else "?",
            "Room": r_map[e.room_id].room_number if e.room_id in r_map else "?",
            "People_Count": e.detected_people_count,
            "Occupancy_Status": e.occupancy_status,
            "Confidence": e.confidence,
            "Model": e.model_used,
            "Source": e.source_mode,
        }
        for e in filtered_occ
    ])

    summary_rows = []
    daily_buckets = {}
    monthly_buckets = {}
    for w in filtered_waste:
        dk = w.detected_at.strftime("%Y-%m-%d")
        mk = w.detected_at.strftime("%Y-%m")
        daily_buckets.setdefault(dk, {"kwh": 0.0, "cost": 0.0, "mins": 0.0, "events": 0})
        daily_buckets[dk]["kwh"] += float(w.estimated_waste_kwh or 0.0)
        daily_buckets[dk]["cost"] += float(w.estimated_cost_inr or 0.0)
        daily_buckets[dk]["mins"] += float(w.duration_minutes or 0.0)
        daily_buckets[dk]["events"] += 1
        monthly_buckets.setdefault(mk, {"kwh": 0.0, "cost": 0.0, "mins": 0.0, "events": 0})
        monthly_buckets[mk]["kwh"] += float(w.estimated_waste_kwh or 0.0)
        monthly_buckets[mk]["cost"] += float(w.estimated_cost_inr or 0.0)
        monthly_buckets[mk]["mins"] += float(w.duration_minutes or 0.0)
        monthly_buckets[mk]["events"] += 1
    for p, vals in sorted(daily_buckets.items()):
        summary_rows.append({"Granularity": "Daily", "Period": p, "Events": vals["events"], "Waste_Duration_Min": round(vals["mins"], 1), "Est_Waste_kWh (Estimated)": round(vals["kwh"], 3), "Est_Cost_INR (Estimated)": round(vals["cost"], 2), "Filter_Scope": f"{sel_b} / {sel_fl} / {sel_rm}"})
    for p, vals in sorted(monthly_buckets.items()):
        summary_rows.append({"Granularity": "Monthly", "Period": p, "Events": vals["events"], "Waste_Duration_Min": round(vals["mins"], 1), "Est_Waste_kWh (Estimated)": round(vals["kwh"], 3), "Est_Cost_INR (Estimated)": round(vals["cost"], 2), "Filter_Scope": f"{sel_b} / {sel_fl} / {sel_rm}"})
    summary_df = pd.DataFrame(summary_rows)

    notif_rows = [
        {
            "Report_Period": period_lbl,
            "Timestamp": a.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            "Channel": "Alert",
            "Code_or_Target": a.alert_code,
            "Building": f"Block {a.building_code}",
            "Room": a.room_number,
            "Est_Waste_kWh (Estimated)": a.estimated_waste_kwh,
            "Status": f"SMS={a.sms_status}, Ack={a.is_acknowledged}",
            "Detail": a.message,
        }
        for a in filtered_alerts
    ]
    for s in sms_logs:
        if _in_range(s.created_at):
            notif_rows.append({
                "Report_Period": period_lbl,
                "Timestamp": s.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                "Channel": f"SMS ({s.provider_name})",
                "Code_or_Target": s.recipient_number,
                "Building": sel_b,
                "Room": s.room_number or "—",
                "Est_Waste_kWh (Estimated)": None,
                "Status": s.delivery_status,
                "Detail": s.message_body,
            })
    for e in email_logs:
        if _in_range(e.created_at):
            notif_rows.append({
                "Report_Period": period_lbl,
                "Timestamp": e.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                "Channel": "Email",
                "Code_or_Target": e.target_entity,
                "Building": sel_b,
                "Room": "—",
                "Est_Waste_kWh (Estimated)": None,
                "Status": e.action_type,
                "Detail": e.detail,
            })
    notif_df = pd.DataFrame(notif_rows)

    t1, t2, t3, t4, t5, t6 = st.tabs([
        "⚡ Energy Wastage",
        "🏫 Room-Wise Energy",
        "🔌 Device Detection",
        "🤖 Occupancy",
        "📅 Daily & Monthly",
        "🔔 Alerts & Notifications",
    ])
    with t1:
        st.dataframe(waste_df, use_container_width=True, hide_index=True)
        st.download_button("⬇ Download CSV — Energy Wastage", _csv_bytes(waste_df), "shadow_energy_wastage_report.csv", "text/csv", type="primary", key="csv_dl_waste")
    with t2:
        st.dataframe(rooms_df, use_container_width=True, hide_index=True)
        st.download_button("⬇ Download CSV — Room-Wise Energy", _csv_bytes(rooms_df), "shadow_room_wise_energy.csv", "text/csv", type="primary", key="csv_dl_rooms")
    with t3:
        st.dataframe(dev_df, use_container_width=True, hide_index=True)
        st.download_button("⬇ Download CSV — Device Detection", _csv_bytes(dev_df), "shadow_device_detection_report.csv", "text/csv", type="primary", key="csv_dl_devices")
    with t4:
        st.dataframe(occ_df, use_container_width=True, hide_index=True)
        st.download_button("⬇ Download CSV — Occupancy", _csv_bytes(occ_df), "shadow_occupancy_report.csv", "text/csv", type="primary", key="csv_dl_occ")
    with t5:
        st.dataframe(summary_df, use_container_width=True, hide_index=True)
        st.download_button("⬇ Download CSV — Daily & Monthly Summary", _csv_bytes(summary_df), "shadow_daily_monthly_energy_summary.csv", "text/csv", type="primary", key="csv_dl_summary")
    with t6:
        st.dataframe(notif_df, use_container_width=True, hide_index=True)
        st.download_button("⬇ Download CSV — Alerts & Notifications", _csv_bytes(notif_df), "shadow_alert_notification_history.csv", "text/csv", type="primary", key="csv_dl_notif")


def render_energy_score_page() -> None:
    render_page_header(
        "Campus Energy Score",
        "Automated efficiency grading (0-100) derived from SQLite room occupancy alignment, active waste events, and connected inventory loads.",
        badge_text="Efficiency Index",
    )

    with get_session() as db:
        buildings = {b.id: b for b in db.query(Building).all()}
        rooms = db.query(Room).order_by(Room.room_number).all()
        waste_events = db.query(WasteEvent).filter_by(status="ACTIVE").all()
        room_loads = {r.id: get_room_estimated_load(db, r.id) for r in rooms}

    room_scores = []
    for r in rooms:
        _, kw, qty = room_loads[r.id]
        active_w = sum(w.estimated_waste_kwh for w in waste_events if w.room_id == r.id)
        if r.waste_status == "OCCUPIED" or r.waste_status == "NORMAL":
            score = 96
        elif r.waste_status == "EMPTY_SCHEDULED":
            score = 84
        elif r.waste_status == "UNKNOWN":
            score = 72
        elif r.waste_status == "POTENTIAL_WASTE":
            penalty = min(55, int(round(18 + active_w * 20)))
            score = max(25, 100 - penalty)
        else:
            score = 80
        grade = "A+" if score >= 95 else ("A" if score >= 85 else ("B" if score >= 75 else ("C" if score >= 60 else "D")))
        room_scores.append({
            "Room": r.room_number,
            "Block": buildings[r.building_id].code if r.building_id in buildings else "?",
            "Status": r.waste_status,
            "Est Load (kW)": kw,
            "Active Waste (kWh)": round(active_w, 2),
            "Energy Score": score,
            "Grade": grade,
        })

    campus_score = round(sum(x["Energy Score"] for x in room_scores) / max(1, len(room_scores)), 1)
    campus_grade = "A" if campus_score >= 85 else ("B" if campus_score >= 75 else ("C" if campus_score >= 60 else "D"))
    grade_clr = "#35d69a" if campus_score >= 85 else ("#ffbd4a" if campus_score >= 70 else "#ff5269")

    c1, c2, c3 = st.columns(3, gap="medium")
    with c1:
        st.markdown(f'<div class="shadow-card"><div class="kpi-title">Overall Campus Energy Score</div><div class="kpi-val" style="color:{grade_clr}">{campus_score} / 100</div><div class="kpi-sub">Grade {campus_grade} · Live SQLite Evaluation</div></div>', unsafe_allow_html=True)
    with c2:
        efficient_cnt = sum(1 for x in room_scores if x["Energy Score"] >= 85)
        st.markdown(f'<div class="shadow-card"><div class="kpi-title">High-Efficiency Rooms</div><div class="kpi-val" style="color:#35d69a">{efficient_cnt} / {len(room_scores)}</div><div class="kpi-sub">Score ≥ 85 (No waste detected)</div></div>', unsafe_allow_html=True)
    with c3:
        flagged_cnt = sum(1 for x in room_scores if x["Energy Score"] < 70)
        st.markdown(f'<div class="shadow-card"><div class="kpi-title">Rooms Needing Inspection</div><div class="kpi-val" style="color:#ff5269">{flagged_cnt}</div><div class="kpi-sub">Potential waste lowering score</div></div>', unsafe_allow_html=True)

    st.markdown("#### 🏆 Room-by-Room Efficiency Scorecard")
    st.dataframe(pd.DataFrame(room_scores).sort_values(by="Energy Score", ascending=False), use_container_width=True, hide_index=True)


# =====================================================================
# 16. TIME MANAGEMENT (DURATION RULES, GRACE PERIOD & TIMERS)
# =====================================================================
def render_time_management_page() -> None:
    render_page_header(
        "Time Management & Duration Rules",
        "Configure empty-room waste duration thresholds, scheduled class grace periods, SMS cooldowns, and inspect active timers.",
        badge_text="Time & Alerts",
    )

    c1, c2 = st.columns([1.1, 1.2], gap="medium")
    with c1:
        with st.container(border=True):
            st.markdown("#### ⏱️ Timing & Threshold Configuration")
            with st.form("time_mgmt_form"):
                wd_th = st.number_input("Potential Waste Duration Threshold (minutes)", 1, 180, int(float(get_setting("waste_duration_threshold_min", "15"))))
                gr_pd = st.number_input("Scheduled Class Grace Period (minutes)", 0, 60, int(float(get_setting("grace_period_min", "5"))))
                sms_cd = st.number_input("Duplicate SMS Suppression Cooldown (minutes)", 1, 180, int(float(get_setting("sms_cooldown_min", "15"))))
                cd_sec = st.number_input("Authorized Dry-Run Countdown Window (seconds)", 10, 300, int(float(get_setting("countdown_seconds", "60"))), step=5)
                conf_int = st.number_input("AI Occupancy Confirmation Interval (seconds)", 2, 120, int(float(get_setting("confirmation_interval_sec", "10"))))
                sub = st.form_submit_button("Save Timing Rules", use_container_width=True)
            if sub:
                actor = st.session_state.current_user["username"]
                set_setting("waste_duration_threshold_min", str(wd_th), actor)
                set_setting("grace_period_min", str(gr_pd), actor)
                set_setting("sms_cooldown_min", str(sms_cd), actor)
                set_setting("countdown_seconds", str(cd_sec), actor)
                set_setting("confirmation_interval_sec", str(conf_int), actor)
                st.success("Timing & duration thresholds persisted to SQLite.")

    with c2:
        with st.container(border=True):
            st.markdown("#### 🕒 Active Empty-Room Duration Timers")
            timers = waste_detector._empty_timers
            if not timers:
                st.info("No active unoccupied room timers running in memory right now.")
            else:
                now_dt = datetime.now()
                t_rows = [
                    {
                        "Room": rm,
                        "Timer Started": st_dt.strftime("%Y-%m-%d %H:%M:%S"),
                        "Elapsed (min)": round((now_dt - st_dt).total_seconds() / 60.0, 2),
                    }
                    for rm, st_dt in timers.items()
                ]
                st.dataframe(pd.DataFrame(t_rows), use_container_width=True, hide_index=True)
                if st.button("Reset All Active Empty Timers", key="tm_reset_timers", use_container_width=True):
                    waste_detector._empty_timers.clear()
                    st.success("All active empty-room duration timers cleared.")
                    st.rerun()


# =====================================================================
# 17. SETTINGS & SYSTEM VERIFICATION
# =====================================================================
def render_settings_page() -> None:
    render_page_header(
        "System Settings & Verification",
        "Campus parameters, detection thresholds, SMS cooldowns, database backups, and automated 12-point verification.",
    )

    t1, t2, t3 = st.tabs(["⚙️ Campus & Threshold Settings", "💾 Database Backup & Health", "🩺 Automated 12-Test Verification"])

    with t1:
        if not has_permission("edit_settings"):
            st.warning("Only Admin users can modify system thresholds.")
        with st.form("settings_form"):
            c1, c2 = st.columns(2)
            with c1:
                cname = st.text_input("Campus Name", value=get_setting("campus_name", "Campus Institute of Technology"))
                wd_th = st.number_input("Waste Duration Threshold (min)", 1, 180, int(float(get_setting("waste_duration_threshold_min", "15"))))
                gr_pd = st.number_input("Scheduled Class Grace Period (min)", 0, 60, int(float(get_setting("grace_period_min", "5"))))
                sms_cd = st.number_input("SMS Duplicate Suppression Cooldown (min)", 1, 180, int(float(get_setting("sms_cooldown_min", "15"))))
            with c2:
                tariff = st.number_input("Electricity Tariff Rate (Rs./kWh)", 1.0, 50.0, float(get_setting("tariff_rate_inr", "8.00")), step=0.5)
                co2_f = st.number_input("CO2 Factor (kg/kWh)", 0.1, 2.0, float(get_setting("co2_kg_per_kwh", "0.82")), step=0.02)
                cd_sec = st.number_input("Dry-Run Countdown Duration (sec)", 10, 300, int(float(get_setting("countdown_seconds", "60"))), step=5)
                sms_prov = st.selectbox("Default SMS Provider", ["fast2sms", "twilio", "msg91"], index=["fast2sms", "twilio", "msg91"].index(get_setting("sms_provider", "fast2sms")) if get_setting("sms_provider", "fast2sms") in ["fast2sms", "twilio", "msg91"] else 0)
            save_btn = st.form_submit_button("Save Settings", use_container_width=True)

        if save_btn and has_permission("edit_settings"):
            actor = st.session_state.current_user["username"]
            set_setting("campus_name", cname.strip(), actor)
            set_setting("waste_duration_threshold_min", str(wd_th), actor)
            set_setting("grace_period_min", str(gr_pd), actor)
            set_setting("sms_cooldown_min", str(sms_cd), actor)
            set_setting("tariff_rate_inr", f"{tariff:.2f}", actor)
            set_setting("co2_kg_per_kwh", f"{co2_f:.2f}", actor)
            set_setting("countdown_seconds", str(cd_sec), actor)
            set_setting("sms_provider", sms_prov, actor)
            st.success("Settings persisted to SQLite database.")

    with t2:
        st.markdown("#### SQLite Persistent Storage Status")
        if st.button("💾 Create Timestamped Database Backup", type="primary", key="db_backup_btn"):
            bpath = create_db_backup()
            st.success(f"Backup written to `{bpath}`")
        st.caption("All campus buildings, floors, rooms, cameras, devices, timetables, occupancy events, waste events, alerts, SMS logs, and shutdown requests persist across restarts in `shadow_campus.db`.")

    with t3:
        st.markdown("#### Automated SHADOW End-to-End Test Suite (12 Core Checks)")
        if st.button("▶ Run All 12 Verification Tests", type="primary", key="sett_run_tests"):
            st.session_state.suite_res = ShadowTestSuite().run_all_tests()
        results = st.session_state.get("suite_res")
        if results:
            passed = sum(1 for r in results if r["status"] == "PASS")
            st.success(f"Verification Complete: {passed}/{len(results)} Tests Passed")
            st.dataframe(pd.DataFrame(results), use_container_width=True, hide_index=True)
