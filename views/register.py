import streamlit as st
from pydantic import ValidationError

from services import auth_service
from utils import ui
from utils.validators import RegisterInput, format_validation_errors


def render() -> None:
    ui.page_header("Create an account", "Register to submit and track complaints")
    left, _ = st.columns([1.3, 1])
    with left:
        with st.form("register_form"):
            full_name = st.text_input("Full name")
            email = st.text_input("Email address")
            phone = st.text_input("Phone number", placeholder="+91 98765 43210")
            address = st.text_area("Address", height=90)
            password = st.text_input("Password", type="password", help="Minimum 8 characters with upper-case, lower-case and a digit.")
            confirm = st.text_input("Confirm password", type="password")
            submitted = st.form_submit_button("Create account", type="primary", width="stretch")
        if submitted:
            try:
                data = RegisterInput(full_name=full_name, email=email, phone=phone, address=address,
                                     password=password, confirm_password=confirm)
            except ValidationError as exc:
                for msg in format_validation_errors(exc):
                    st.error(msg)
            else:
                ok, _ = ui.run(lambda s: auth_service.register_user(s, data), spinner="Creating account...")
                if ok:
                    st.success("Account created. You can now sign in.")
                    st.page_link("views/login.py", label="Go to sign in", icon=":material/login:")
        st.caption("Staff and administrator accounts are created by an administrator.")


render()
