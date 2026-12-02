import streamlit as st

from services import notification_service as notes
from utils import session, ui
from utils.helpers import fmt_dt


def render() -> None:
    user = session.require_role("User", "Staff", "Admin")
    ui.page_header("Notifications", "Updates about your complaints")
    items = ui.load(lambda s: notes.list_notifications(s, user.id), [])
    if not items:
        ui.empty_state("You have no notifications.", "🔔")
        return
    unread = sum(not n["is_read"] for n in items)
    if unread and st.button(f"Mark all {unread} as read"):
        ui.run(lambda s: notes.mark_all_read(s, user.id), rerun=True)
    for n in items:
        with st.container(border=True):
            st.markdown(("**" + n["message"] + "**") if not n["is_read"] else n["message"])
            st.caption(fmt_dt(n["created_at"]))
    st.caption("Notifications are shown in the app only; no e-mail or SMS is sent.")


render()
