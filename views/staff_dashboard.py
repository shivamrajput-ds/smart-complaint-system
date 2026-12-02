import streamlit as st

from config.constants import OPEN_STATUSES, PRIORITIES, ROLE_STAFF
from services import analytics_service as an, complaint_service as cs
from utils import session, ui
from utils.components import complaints_table, remark_panel, render_detail, status_panel


def render() -> None:
    user = session.require_role(ROLE_STAFF)
    ui.page_header("Staff workspace", "Complaints assigned to you")

    df = ui.load(lambda s: an.complaints_frame(s, staff_id=user.id), None)
    if df is None:
        return
    k = an.kpis(df)
    handled = ui.load(lambda s: cs.list_complaints(s, user, scope="handled"), [])
    ui.kpi_row([("Assigned to me", int(df["is_open"].sum()), "Open complaints"),
                ("In progress", k["in_progress"], "Currently working"),
                ("Overdue", k["overdue"], "Past SLA deadline", "bad" if k["overdue"] else "ok"),
                ("Handled", len(handled), "Resolved or reassigned", "ok")])

    tab_active, tab_done = st.tabs(["Assigned to me", "Previously handled"])
    with tab_active:
        c1, c2, c3 = st.columns([2, 1.3, 1.3])
        search = c1.text_input("Search", key="st_search", placeholder="Complaint ID or title")
        prio = c2.selectbox("Priority", [None] + PRIORITIES, key="st_prio", format_func=lambda v: v or "All priorities")
        stat = c3.selectbox("Status", [None] + list(OPEN_STATUSES), key="st_stat", format_func=lambda v: v or "All statuses")
        rows = ui.load(lambda s: cs.list_complaints(s, user, search=search, priority=prio,
                                                   statuses=[stat] if stat else None), [])
        cid = complaints_table(rows, key="st", empty_message="Nothing is assigned to you right now.")
        if cid:
            d = ui.load(lambda s: cs.get_complaint_detail(s, user, cid), None)
            if d:
                st.divider()
                render_detail(user, d, staff_view=True)
                t1, t2 = st.tabs(["Update status", "Add remark"])
                with t1:
                    status_panel(user, d, "stf")
                with t2:
                    remark_panel(user, d, "stf")
    with tab_done:
        cid = complaints_table(handled, key="sh", empty_message="You have not handled any complaints yet.")
        if cid:
            d = ui.load(lambda s: cs.get_complaint_detail(s, user, cid), None)
            if d:
                st.divider()
                render_detail(user, d, staff_view=True)


render()
