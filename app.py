"""Smart Complaint Management System - Streamlit entry point.

Run:  uv run streamlit run app.py
"""
import streamlit as st

st.set_page_config(page_title="Smart Complaint Management System", page_icon="🏛️", layout="wide",
                   initial_sidebar_state="expanded")

from config.constants import ROLE_ADMIN, ROLE_STAFF, ROLE_USER  # noqa: E402
from config.settings import ConfigError, get_settings  # noqa: E402
from database.connection import diagnose_error, error_text, session_scope  # noqa: E402
from database.init_db import initialize_database  # noqa: E402
from services import auth_service, notification_service  # noqa: E402
from utils import session, ui  # noqa: E402

ui.inject_css()


@st.cache_resource(show_spinner="Connecting to SQL Server and preparing the database...")
def bootstrap() -> dict:
    """Create database/tables once per server process. Failures are NOT cached, so 'Retry' works."""
    return initialize_database()


def show_startup_error(title: str, detail: str, hints: list[str]) -> None:
    ui.page_header("Cannot start the application", title)
    st.error("The actual error reported:")
    st.code(detail, language="text")
    st.markdown("**How to fix it**")
    for h in hints:
        st.markdown(f"- {h}")
    if st.button("Retry connection", type="primary"):
        st.rerun()
    st.stop()


def build_navigation(user):
    P = st.Page
    if user is None:
        return st.navigation([P("views/login.py", title="Sign in", icon=":material/login:", default=True),
                              P("views/register.py", title="Register", icon=":material/person_add:")], position="sidebar")
    account = P("views/account.py", title="My account", icon=":material/manage_accounts:")
    notif = P("views/notifications.py", title="Notifications", icon=":material/notifications:")
    if user.role == ROLE_ADMIN:
        return st.navigation({
            "Overview": [P("views/admin_dashboard.py", title="Dashboard", icon=":material/dashboard:", default=True),
                         P("views/admin_analytics.py", title="SLA & Insights", icon=":material/insights:")],
            "Manage": [P("views/admin_complaints.py", title="Complaints", icon=":material/assignment:"),
                       P("views/admin_users.py", title="Users & Staff", icon=":material/group:")],
            "Account": [notif, account]})
    if user.role == ROLE_STAFF:
        return st.navigation({"Work": [P("views/staff_dashboard.py", title="My Assignments", icon=":material/assignment_ind:", default=True)],
                              "Account": [notif, account]})
    return st.navigation({
        "Complaints": [P("views/user_dashboard.py", title="Dashboard", icon=":material/dashboard:", default=True),
                       P("views/submit_complaint.py", title="Submit Complaint", icon=":material/edit_note:"),
                       P("views/complaint_tracking.py", title="My Complaints", icon=":material/search:")],
        "Account": [notif, account]})


def main() -> None:
    # 1. configuration
    try:
        get_settings()
    except ConfigError as exc:
        show_startup_error("Configuration problem", str(exc),
                           ["Edit the .env file in the project folder (see .env.example).",
                            "DB_SERVER must be set, e.g. DB_SERVER=SHIVAM_RAJPUT\\SQLEXPRESS"])

    # 2. database
    try:
        bootstrap()
    except Exception as exc:  # noqa: BLE001 - shown to the user with fixes
        show_startup_error("Could not connect to Microsoft SQL Server", error_text(exc), diagnose_error(exc))

    # 3. session: re-validate the logged-in user on every run (role/active changes apply immediately)
    user = session.current_user()
    unread = 0
    if user:
        try:
            with session_scope() as s:
                fresh = auth_service.get_session_user(s, user.id)
                unread = notification_service.unread_count(s, user.id) if fresh else 0
        except Exception as exc:  # noqa: BLE001
            show_startup_error("Lost connection to SQL Server", error_text(exc), diagnose_error(exc))
        if fresh is None:
            session.logout()
            st.rerun()
        st.session_state[session.KEY] = user = fresh

    nav = build_navigation(user)
    with st.sidebar:
        st.markdown('<div class="cm-brand">🏛️ Smart Complaint<br>Management System</div>', unsafe_allow_html=True)
        if user:
            st.markdown(f"**{user.full_name}**  \n<span class='cm-muted'>{user.role}</span>", unsafe_allow_html=True)
            if unread:
                st.caption(f"🔔 {unread} unread notification(s)")
            if st.button("Sign out", icon=":material/logout:", width="stretch"):
                session.logout()
                st.rerun()
    ui.show_flash()
    nav.run()


main()
