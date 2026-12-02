"""Streamlit session handling and role guards (state lives server-side)."""
from __future__ import annotations

import streamlit as st

from services.auth_service import SessionUser

KEY = "auth_user"


def current_user() -> SessionUser | None:
    return st.session_state.get(KEY)


def login(user: SessionUser) -> None:
    st.session_state.clear()          # drop any state from a previous user
    st.session_state[KEY] = user


def logout() -> None:
    st.session_state.clear()


def require_role(*roles: str) -> SessionUser:
    """Guard for every protected page: stops rendering if the role does not match."""
    user = current_user()
    if user is None or user.role not in roles:
        st.error("You are not authorised to view this page.")
        st.stop()
    return user
