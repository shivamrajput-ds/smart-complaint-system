import streamlit as st

from config.constants import S_CLOSED, S_REOPENED, S_RESOLVED, ROLE_USER, STATUSES
from services import complaint_service as cs
from utils import session, ui
from utils.components import complaints_table, render_detail


def render() -> None:
    user = session.require_role(ROLE_USER)
    ui.page_header("My complaints", "Search, filter and track every complaint you have submitted")

    c1, c2, c3 = st.columns([2, 2, 1.2])
    search = c1.text_input("Search by Complaint ID or title", placeholder="CMP-20260101-ABC123")
    statuses = c2.multiselect("Status", STATUSES)
    sort = c3.selectbox("Sort by", ["newest", "priority", "oldest"], format_func=str.capitalize)

    rows = ui.load(lambda s: cs.list_complaints(s, user, search=search, statuses=statuses, sort=sort), [])
    cid = complaints_table(rows, key="mc", empty_message="No complaints found. Try a different search or clear the filters.")
    if cid is None:
        return
    d = ui.load(lambda s: cs.get_complaint_detail(s, user, cid), None)
    if d is None:
        return
    st.divider()
    render_detail(user, d)

    if d["status"] == S_RESOLVED:
        st.markdown("#### Is the issue fixed?")
        a, b = st.columns(2)
        if S_CLOSED in d["allowed_transitions"] and a.button("Confirm resolution and close", type="primary", key=f"close{cid}"):
            ui.run(lambda s: cs.change_status(s, user, cid, S_CLOSED, "Citizen confirmed the resolution."),
                   success="Complaint closed. Thank you!", rerun=True)
        if d["can_reopen"]:
            with b.expander("Not resolved? Reopen this complaint"):
                reason = st.text_area("Why should this be reopened?", key=f"rr{cid}", max_chars=2000)
                if st.button("Reopen complaint", key=f"ro{cid}"):
                    ui.run(lambda s: cs.reopen_complaint(s, user, cid, reason), success="Complaint reopened.", rerun=True)
        else:
            b.caption(d["reopen_message"])


render()
