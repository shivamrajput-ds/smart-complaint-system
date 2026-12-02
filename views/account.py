import streamlit as st

from database.models import User
from services import auth_service
from utils import session, ui


def render() -> None:
    user = session.require_role("User", "Staff", "Admin")
    ui.page_header("My account", "Profile and password")
    st.markdown(f"**Name:** {user.full_name}  \n**Email:** {user.email}  \n**Role:** {user.role}")
    st.subheader("Change password")
    left, _ = st.columns([1, 1.2])
    with left:
        with st.form("pw_form", clear_on_submit=True):
            cur = st.text_input("Current password", type="password")
            new = st.text_input("New password", type="password")
            again = st.text_input("Confirm new password", type="password")
            go = st.form_submit_button("Update password", type="primary")
        if go:
            if new != again:
                st.error("New passwords do not match.")
            else:
                ui.run(lambda s: auth_service.change_own_password(s, user, cur, new), success="Password updated.", rerun=True)


render()
