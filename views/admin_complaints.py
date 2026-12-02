import streamlit as st

from config.constants import CATEGORIES, PRIORITIES, ROLE_ADMIN, STATUSES
from services import assignment_service as asg, auth_service, complaint_service as cs
from services.duplicate_service import find_duplicates
from utils import session, ui
from utils.components import complaints_table, remark_panel, render_detail, status_panel


def render() -> None:
    admin = session.require_role(ROLE_ADMIN)
    ui.page_header("Complaint management", "Search, route and resolve complaints across all departments")

    departments = ui.load(lambda s: auth_service.list_departments(s), [])
    staff = ui.load(lambda s: asg.list_assignable_staff(s, admin), [])
    dept_by_id = {d["id"]: d["name"] for d in departments}

    c1, c2, c3 = st.columns([2, 2, 1.3])
    search = c1.text_input("Search", placeholder="Complaint ID, title or citizen name", key="ac_search")
    statuses = c2.multiselect("Status", STATUSES, key="ac_status")
    sort = c3.selectbox("Sort by", ["priority", "newest", "oldest"], format_func=lambda v: {"priority": "Priority (highest first)"}.get(v, v.capitalize()), key="ac_sort")
    c1, c2, c3, c4 = st.columns(4)
    prio = c1.selectbox("Priority", [None] + PRIORITIES, format_func=lambda v: v or "All", key="ac_prio")
    cat = c2.selectbox("Category", [None] + CATEGORIES, format_func=lambda v: v or "All", key="ac_cat")
    dept = c3.selectbox("Department", [None] + list(dept_by_id), format_func=lambda v: dept_by_id.get(v, "All"), key="ac_dept")
    staff_by_id = {s["id"]: s["name"] for s in staff}
    who = c4.selectbox("Assigned to", [None] + list(staff_by_id), format_func=lambda v: staff_by_id.get(v, "Anyone"), key="ac_staff")
    overdue = st.checkbox("Only overdue (past SLA deadline)", key="ac_overdue")

    rows = ui.load(lambda s: cs.list_complaints(s, admin, search=search, statuses=statuses, priority=prio, category=cat,
                                               department_id=dept, staff_id=who, overdue_only=overdue, sort=sort), [])
    cid = complaints_table(rows, key="ac", show_owner=True, show_staff=True)
    if cid is None:
        return
    d = ui.load(lambda s: cs.get_complaint_detail(s, admin, cid), None)
    if d is None:
        return
    st.divider()
    render_detail(admin, d)

    st.markdown("#### Manage this complaint")
    t_assign, t_status, t_remark, t_dup = st.tabs(["Assign & route", "Update status", "Add remark", "Similar complaints"])
    with t_assign:
        a, b = st.columns(2)
        with a:
            ordered = ui.load(lambda s: asg.list_assignable_staff(s, admin, d["department_id"]), [])
            if not ordered:
                st.warning("No active staff accounts exist yet. Create one under 'Users & Staff'.")
            else:
                sid = st.selectbox("Assign to staff", [s["id"] for s in ordered], key=f"as{cid}",
                                   format_func=lambda i: next(f'{s["name"]} ({s["department"] or "no department"})' for s in ordered if s["id"] == i))
                note = st.text_input("Instructions for staff (optional)", key=f"an{cid}", max_chars=400)
                if st.button("Assign staff", type="primary", key=f"ab{cid}"):
                    ui.run(lambda s: asg.assign_staff(s, admin, cid, sid, note), success="Staff assigned.", rerun=True)
        with b:
            ids = list(dept_by_id)
            new_dept = st.selectbox("Department", ids, index=ids.index(d["department_id"]) if d["department_id"] in ids else 0,
                                    format_func=dept_by_id.get, key=f"dp{cid}")
            if st.button("Save department", key=f"db{cid}"):
                ui.run(lambda s: asg.assign_department(s, admin, cid, new_dept), success="Department updated.", rerun=True)
            new_prio = st.selectbox("Priority", PRIORITIES, index=PRIORITIES.index(d["priority"]), key=f"pr{cid}")
            if st.button("Save priority", key=f"pb{cid}"):
                ui.run(lambda s: asg.set_priority(s, admin, cid, new_prio), success="Priority updated (SLA recalculated).", rerun=True)
    with t_status:
        status_panel(admin, d, "adm")
    with t_remark:
        remark_panel(admin, d, "adm")
    with t_dup:
        hits = ui.load(lambda s: find_duplicates(s, title=d["title"], description=d["description"], category=d["category"],
                                                location=d["location"], exclude_id=cid), [])
        if d["possible_duplicate_of_id"]:
            st.warning("The citizen submitted this after being warned about a similar complaint.")
        if not hits:
            st.info("No similar complaints found (text similarity, same category, last 30 days or still open).")
        for h in hits:
            st.markdown(f"- `{h['code']}` - {h['status']} - {h['location']} - similarity {h['score']:.0%}")
        st.caption("Similarity uses TF-IDF text matching, not AI.")


render()
