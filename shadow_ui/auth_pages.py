"""
SHADOW - SpeakIT-Inspired Authentication (Sign In + Add New User) & Role-Based User Management
Emerald Green (#35d69a), Deep Navy (#f0f7ff), Clean White (#081a2e), Light Slate (#040d18).
Never hardcodes or publicly prints administrator passwords in frontend source code.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from shadow_core.config import hash_password, verify_password
from shadow_core.database import User, get_session, log_activity
from shadow_ui.theme import get_logo_b64, render_page_header


ROLE_PERMISSIONS = {
    "Admin": {"manage_users", "manage_campus", "manage_sms", "control_shutdown", "edit_settings", "view"},
    "Facility Manager": {"manage_campus", "manage_sms", "control_shutdown", "view"},
    "Faculty": {"view"},
    "Viewer": {"view"},
}


def has_permission(perm: str) -> bool:
    user = st.session_state.get("current_user") or {}
    role = user.get("role", "Viewer")
    return perm in ROLE_PERMISSIONS.get(role, {"view"})


def render_login_page() -> None:
    """Renders SpeakIT-inspired split enterprise SaaS login + New User Registration screen."""
    logo_b64 = get_logo_b64()
    st.markdown(
        """
        <style>
        html, body, .stApp { background: #040d18 !important; color: #f0f7ff !important; }
        section[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"] { display: none !important; }
        .login-hero {
            background: linear-gradient(145deg, #07192d 0%, #030e1a 60%, #082942 100%);
            border: 1px solid #143d5d;
            border-radius: 20px;
            padding: 44px 36px;
            color: #eaf4ff;
            box-shadow: 0 20px 50px rgba(0, 0, 0, 0.55);
            min-height: 490px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
        }
        .login-badge {
            display: inline-block;
            background: rgba(84, 214, 232, 0.14);
            border: 1px solid rgba(84, 214, 232, 0.45);
            color: #54d6e8;
            padding: 5px 14px;
            border-radius: 999px;
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.8px;
            text-transform: uppercase;
            width: fit-content;
        }
        .login-card {
            background: #081a2e;
            border: 1px solid #143d5d;
            border-radius: 20px;
            padding: 28px 30px;
            box-shadow: 0 12px 36px rgba(0, 0, 0, 0.45);
            margin-bottom: 10px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    _, col_left, col_right, _ = st.columns([0.4, 1.15, 1.0, 0.4], gap="large")

    with col_left:
        logo_img = (
            f'<img src="data:image/png;base64,{logo_b64}" style="height:56px;width:56px;object-fit:contain;filter:drop-shadow(0 0 16px rgba(84,214,232,0.45));" />'
            if logo_b64
            else '<div style="font-size:44px">⚡</div>'
        )
        st.markdown(
            f"""
            <div class="login-hero">
                <div>
                    <div style="display:flex;align-items:center;gap:14px;margin-bottom:26px;">
                        {logo_img}
                        <div>
                            <div style="font-size:28px;font-weight:800;letter-spacing:2px;color:#f0f7ff;">SHADOW</div>
                            <div style="font-size:12px;color:#54d6e8;font-weight:600;">Campus Energy Digital Twin</div>
                        </div>
                    </div>
                    <div class="login-badge">AI Vision · Zero Energy Meters · Real SMS Alerts</div>
                    <h2 style="font-size:30px;font-weight:800;line-height:1.25;margin-top:22px;color:#f0f7ff;">
                        See the room.<br>Understand the load.<br>Detect the waste.
                    </h2>
                    <p style="font-size:14px;color:#9bbbd9;line-height:1.65;margin-top:16px;">
                        Non-intrusive YOLO + OpenCV occupancy auditing, live campus digital twin hierarchy,
                        schedule-aware waste detection, and direct mobile SMS alert dispatch.
                    </p>
                </div>
                <div style="border-top:1px solid rgba(255,255,255,0.14);padding-top:16px;font-size:12px;color:#7fa3bf;">
                    Enterprise Cyber-Physical Architecture · SQLite Persistent Storage · Role-Based Security
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col_right:
        st.markdown(
            """
            <div class="login-card">
                <div style="font-size:22px;font-weight:800;color:#f0f7ff;">Sign in to SHADOW</div>
                <div style="font-size:13px;color:#7fa3bf;margin-top:4px;">
                    Authorized Campus Energy Monitoring Portal
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        tab_signin, tab_register = st.tabs(["🔐 Sign In", "🆕 Add New User"])

        with tab_signin:
            with st.container(border=True):
                username_or_email = st.text_input("Username or Email", placeholder="Enter username or email", key="login_user")
                show_pw = st.checkbox("Show password", value=False, key="login_show_pw")
                password = st.text_input(
                    "Password",
                    placeholder="Enter your password",
                    type="default" if show_pw else "password",
                    key="login_pw",
                )

                if st.button("Sign In to Dashboard →", type="primary", use_container_width=True, key="login_submit"):
                    ident = username_or_email.strip().lower()
                    if not ident or not password:
                        st.error("Please enter both username/email and password.")
                    else:
                        with get_session() as db:
                            user = (
                                db.query(User)
                                .filter((User.username == ident) | (User.email == ident))
                                .first()
                            )
                            if not user:
                                all_u = db.query(User).all()
                                user = next(
                                    (u for u in all_u if u.username.lower() == ident or u.email.lower() == ident),
                                    None,
                                )
                            if user and not user.is_active:
                                st.error("This account is disabled. Contact the campus administrator.")
                            elif user and verify_password(password, user.password_hash):
                                st.session_state.logged_in = True
                                st.session_state.current_user = {
                                    "id": user.id,
                                    "username": user.username,
                                    "full_name": user.full_name,
                                    "email": user.email,
                                    "role": user.role,
                                }
                                st.session_state.page = "Dashboard"
                                db.commit()
                                log_activity(user.username, "LOGIN_SUCCESS", user.username, f"Role={user.role}", level="SECURITY")
                                st.rerun()
                            else:
                                log_activity(ident or "unknown", "LOGIN_FAILED", ident, "Invalid credentials", level="SECURITY")
                                st.error("Invalid username/email or password.")

        with tab_register:
            with st.container(border=True):
                st.markdown("##### Register New Campus Account")
                with st.form("self_register_form"):
                    reg_name = st.text_input("Full Name", placeholder="e.g., Prof. Anitha Devi")
                    reg_user = st.text_input("Choose Username", placeholder="e.g., faculty_anitha")
                    reg_mail = st.text_input("Campus Email", placeholder="e.g., anitha@campus.edu")
                    reg_phone = st.text_input("Mobile Number (Optional)", placeholder="+919876543210")
                    reg_role = st.selectbox("Requested Role", ["Faculty", "Viewer"])
                    reg_pw = st.text_input("Password (min 8 chars)", type="password")
                    reg_pw2 = st.text_input("Confirm Password", type="password")
                    reg_btn = st.form_submit_button("Create New User Account →", use_container_width=True)

                if reg_btn:
                    uname_clean = reg_user.strip().lower()
                    if not reg_name.strip() or not uname_clean or not reg_mail.strip():
                        st.error("Please fill in Full Name, Username, and Email.")
                    elif len(reg_pw) < 8:
                        st.error("Password must be at least 8 characters long.")
                    elif reg_pw != reg_pw2:
                        st.error("Passwords do not match.")
                    else:
                        with get_session() as db:
                            exists = db.query(User).filter((User.username == uname_clean) | (User.email == reg_mail.strip().lower())).first()
                            if exists:
                                st.error("Username or Email already exists. Choose another.")
                            else:
                                db.add(
                                    User(
                                        username=uname_clean,
                                        full_name=reg_name.strip(),
                                        email=reg_mail.strip().lower(),
                                        phone=reg_phone.strip(),
                                        role=reg_role,
                                        password_hash=hash_password(reg_pw),
                                        is_active=True,
                                    )
                                )
                                log_activity(uname_clean, "USER_SELF_REGISTERED", uname_clean, f"Role={reg_role}", "SECURITY")
                                st.success(f"Account '{uname_clean}' created! Switch to the Sign In tab to log in.")


def render_user_management_page() -> None:
    render_page_header(
        "User Management & Password Settings",
        "Change your password anytime, add new campus users, and manage role-based permissions.",
        badge_text="RBAC Security",
    )

    cur_u = st.session_state.get("current_user") or {}

    with st.expander("🔑 Change My Password", expanded=True):
        with st.form("self_change_pw_form"):
            cp_old = st.text_input("Current Password", type="password")
            cp_new1 = st.text_input("New Password (minimum 8 characters)", type="password")
            cp_new2 = st.text_input("Confirm New Password", type="password")
            cp_sub = st.form_submit_button("Update My Password", use_container_width=True)
        if cp_sub:
            if len(cp_new1) < 8:
                st.error("New password must be at least 8 characters.")
            elif cp_new1 != cp_new2:
                st.error("New passwords do not match.")
            else:
                with get_session() as db:
                    u_row = db.query(User).filter_by(username=cur_u.get("username")).first()
                    if not u_row or not verify_password(cp_old, u_row.password_hash):
                        st.error("Current password is incorrect.")
                    else:
                        u_row.password_hash = hash_password(cp_new1)
                        log_activity(u_row.username, "PASSWORD_CHANGED", u_row.username, "User updated own password", "SECURITY")
                        st.success("Password updated successfully in SQLite database!")

    if not has_permission("manage_users"):
        st.info("You can update your own password above. Admin role is required to manage other user accounts.")
        return

    with get_session() as db:
        users = db.query(User).order_by(User.id.asc()).all()

    df = pd.DataFrame([
        {
            "ID": u.id,
            "Username": u.username,
            "Full Name": u.full_name,
            "Email": u.email,
            "Phone": u.phone or "—",
            "Role": u.role,
            "Status": "Active" if u.is_active else "Disabled",
            "Created": u.created_at.strftime("%Y-%m-%d %H:%M"),
        }
        for u in users
    ])
    st.dataframe(df, use_container_width=True, hide_index=True)

    c1, c2 = st.columns(2, gap="medium")
    with c1:
        with st.container(border=True):
            st.markdown("#### ➕ Add New User (Admin)")
            with st.form("um_add_user"):
                nu_user = st.text_input("Username", placeholder="faculty_eee")
                nu_name = st.text_input("Full Name", placeholder="Prof. Priya Sharma")
                nu_mail = st.text_input("Email", placeholder="priya@campus.edu")
                nu_phone = st.text_input("Mobile (+91...)", placeholder="+919876543210")
                nu_role = st.selectbox("Role", ["Admin", "Facility Manager", "Faculty", "Viewer"])
                nu_pw = st.text_input("Initial Password (min 8 chars)", type="password")
                sub = st.form_submit_button("Create Account", use_container_width=True)
            if sub:
                if not nu_user.strip() or not nu_name.strip() or len(nu_pw) < 8:
                    st.error("Provide username, full name, and a password of at least 8 characters.")
                else:
                    try:
                        with get_session() as db:
                            db.add(
                                User(
                                    username=nu_user.strip().lower(),
                                    full_name=nu_name.strip(),
                                    email=nu_mail.strip() or f"{nu_user.strip()}@campus.edu",
                                    phone=nu_phone.strip(),
                                    role=nu_role,
                                    password_hash=hash_password(nu_pw),
                                    is_active=True,
                                )
                            )
                        log_activity(cur_u["username"], "USER_CREATED", nu_user.strip(), f"Role={nu_role}", "SECURITY")
                        st.success(f"User '{nu_user.strip()}' created.")
                        st.rerun()
                    except Exception as ex:
                        st.error(f"Could not create user: {ex}")

    with c2:
        with st.container(border=True):
            st.markdown("#### ✏️ Edit Role / Reset Password / Delete")
            usernames = [u.username for u in users]
            sel_u = st.selectbox("Select User", usernames, key="um_sel_u")
            sel_obj = next((u for u in users if u.username == sel_u), None)
            if sel_obj:
                new_role = st.selectbox(
                    "Role",
                    ["Admin", "Facility Manager", "Faculty", "Viewer"],
                    index=["Admin", "Facility Manager", "Faculty", "Viewer"].index(sel_obj.role)
                    if sel_obj.role in ["Admin", "Facility Manager", "Faculty", "Viewer"]
                    else 3,
                    key="um_edit_role",
                )
                new_active = st.checkbox("Account Active", value=sel_obj.is_active, key="um_edit_active")
                new_pw = st.text_input("New Password (leave blank to keep existing)", type="password", key="um_edit_pw")
                b1, b2 = st.columns(2)
                with b1:
                    if st.button("Save User Changes", type="primary", use_container_width=True, key="um_save_btn"):
                        with get_session() as db:
                            u = db.get(User, sel_obj.id)
                            if u:
                                u.role = new_role
                                u.is_active = new_active
                                if new_pw.strip():
                                    if len(new_pw.strip()) < 8:
                                        st.error("New password must be at least 8 characters.")
                                        st.stop()
                                    u.password_hash = hash_password(new_pw.strip())
                        log_activity(cur_u["username"], "USER_UPDATED", sel_u, f"Role={new_role}, Active={new_active}", "SECURITY")
                        st.success(f"Updated '{sel_u}'.")
                        st.rerun()
                with b2:
                    if st.button("Delete User", use_container_width=True, key="um_del_btn"):
                        if sel_u == cur_u["username"]:
                            st.error("Cannot delete the currently signed-in administrator.")
                        else:
                            with get_session() as db:
                                u = db.get(User, sel_obj.id)
                                if u:
                                    db.delete(u)
                            log_activity(cur_u["username"], "USER_DELETED", sel_u, "Deleted user", "SECURITY")
                            st.success(f"Deleted '{sel_u}'.")
                            st.rerun()
