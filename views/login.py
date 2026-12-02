import streamlit as st

from services import auth_service
from utils import session, ui


def render() -> None:
    ui.page_header("Sign in", "Smart Complaint Management System - citizen, staff and administrator access")
    left, _ = st.columns([1.1, 1])
    with left:
        with st.form("login_form"):
            email = st.text_input("Email address", autocomplete="email")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
        if submitted:
            if not email or not password:
                st.error("Enter your email and password.")
            else:
                ok, user = ui.run(lambda s: auth_service.authenticate(s, email, password), spinner="Signing in...")
                if ok:
                    session.login(user)
                    st.rerun()
        st.page_link("views/register.py", label="New here? Create a citizen account", icon=":material/person_add:")


render()
