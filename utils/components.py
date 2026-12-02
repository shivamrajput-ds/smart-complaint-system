"""Reusable complaint widgets: list table, detail panel, history timeline."""
from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st

from database.connection import session_scope
from services import complaint_service as cs
from utils.helpers import fmt_dt, fmt_duration, time_left
from utils.ui import empty_state, priority_badge, status_badge, text_block


def complaints_table(rows: list[dict], *, key: str, show_owner: bool = False, show_staff: bool = False,
                     empty_message: str = "No complaints match your filters.") -> int | None:
    """Show a table and a picker; returns the selected complaint's database id."""
    if not rows:
        empty_state(empty_message)
        return None
    data = []
    for r in rows:
        row = {"Complaint ID": r["code"], "Title": r["title"], "Category": r["category"], "Priority": r["priority"],
               "Status": r["status"], "Department": r["department"] or "-", "Submitted": fmt_dt(r["created_at"], False),
               "SLA": ("OVERDUE" if r["is_overdue"] else "On track") if r["status"] in
                      ("Submitted", "Acknowledged", "Assigned", "In Progress", "Reopened") else "-"}
        if show_owner:
            row["Citizen"] = r["owner"]
        if show_staff:
            row["Assigned To"] = r["assigned_to"] or "-"
        data.append(row)
    st.dataframe(pd.DataFrame(data), hide_index=True, width="stretch", height=min(420, 40 + 35 * len(data)))
    st.caption(f"{len(rows)} complaint(s)")
    labels = {r["id"]: f'{r["code"]}  -  {r["title"][:70]}' for r in rows}
    return st.selectbox("Open complaint", options=list(labels), format_func=labels.get, key=f"{key}_pick",
                        index=None, placeholder="Select a complaint to view details")


def render_history(history: list[dict]) -> None:
    if not history:
        empty_state("No history recorded yet.")
        return
    items = ""
    for h in reversed(history):
        change = (f'{escape(h["previous_status"])} &rarr; <b>{escape(h["new_status"])}</b>'
                  if h["previous_status"] and h["previous_status"] != h["new_status"]
                  else f'<b>{escape(h["new_status"])}</b>')
        tag = " &middot; <i>internal remark</i>" if h["is_internal"] else ""
        remark = f'<div class="cm-text">{escape(h["remarks"])}</div>' if h["remarks"] else ""
        items += (f'<div class="item {"internal" if h["is_internal"] else ""}"><div>{change}</div>{remark}'
                  f'<div class="meta">{escape(h["updated_by"])} ({escape(h["role"])}) &middot; {fmt_dt(h["created_at"])}{tag}</div></div>')
    st.markdown(f'<div class="cm-tl">{items}</div>', unsafe_allow_html=True)


def _download(actor, att: dict) -> None:
    def fetch() -> bytes:
        with session_scope() as s:
            return cs.get_attachment(s, actor, att["id"])[2]
    st.download_button(f'{att["filename"]}  ({att["size"] / 1024:.0f} KB)', data=fetch, file_name=att["filename"],
                       mime=att["content_type"], key=f'dl_{att["id"]}', icon=":material/download:")


def render_detail(actor, d: dict, *, staff_view: bool = False) -> None:
    """Full complaint detail with Details / History / Attachments tabs."""
    st.markdown(f"### {escape(d['code'])}  \n**{escape(d['title'])}**")
    flags = status_badge(d["status"]) + priority_badge(d["priority"])
    if d["is_overdue"]:
        flags += '<span class="cm-badge" style="background:#F9DADA;color:#9B1C1C">SLA overdue</span>'
    if d["possible_duplicate_of_id"]:
        flags += '<span class="cm-badge" style="background:#FFF1D6;color:#8A5A00">Possible duplicate</span>'
    st.markdown(flags, unsafe_allow_html=True)

    t_details, t_history, t_files = st.tabs(["Details", "Status history", f"Attachments ({len(d['attachments'])})"])
    with t_details:
        c1, c2, c3 = st.columns(3)
        c1.markdown(f"**Category**  \n{d['category']}")
        c2.markdown(f"**Department**  \n{d['department'] or 'Not assigned'}")
        c3.markdown(f"**Assigned to**  \n{d['assigned_to'] or 'Not yet assigned'}")
        c1, c2, c3 = st.columns(3)
        c1.markdown(f"**Submitted**  \n{fmt_dt(d['created_at'])}")
        c2.markdown(f"**SLA deadline**  \n{fmt_dt(d['due_at'])}  \n<span class='cm-muted'>{time_left(d['due_at']) if d['status'] in ('Submitted','Acknowledged','Assigned','In Progress','Reopened') else ''}</span>", unsafe_allow_html=True)
        res_h = (d["resolved_at"] - d["created_at"]).total_seconds() / 3600 if d["resolved_at"] else None
        c3.markdown(f"**Resolution time**  \n{fmt_duration(res_h)}")
        st.markdown(f"**Location:** {escape(d['location'])}")
        st.markdown("**Description**")
        text_block(d["description"])
        if d["rejection_reason"] and d["status"] == "Rejected":
            st.error(f"Rejected: {d['rejection_reason']}")
        if d["reopen_count"]:
            st.caption(f"Reopened {d['reopen_count']} time(s).")
        if d["owner_contact"]:
            st.markdown("**Complainant**")
            oc = d["owner_contact"]
            st.markdown(f"{escape(d['owner_name'])} &middot; {escape(oc['email'])} &middot; {escape(oc['phone'])}  \n{escape(oc['address'])}",
                        unsafe_allow_html=True)
    with t_history:
        render_history(d["history"])
    with t_files:
        if not d["attachments"]:
            empty_state("No attachments were uploaded for this complaint.", "📎")
        for att in d["attachments"]:
            _download(actor, att)


# ------------------------------------------------------------ action panels
def status_panel(actor, d: dict, key: str) -> None:
    """Move the complaint to the next allowed status (staff / admin)."""
    from config.constants import REMARKS_REQUIRED, S_ASSIGNED
    from utils.ui import run

    options = d["allowed_transitions"]
    if not options:
        st.info(f"No status changes are available while the complaint is '{d['status']}'.")
        return
    uid = f"{key}_{d['id']}_{d['status']}"
    new = st.selectbox("Move to status", options, key=f"{uid}_ns")
    required = new in REMARKS_REQUIRED
    remarks = st.text_area("Remarks (required)" if required else "Remarks (optional)", key=f"{uid}_rm", max_chars=2000,
                           placeholder="Rejection reason" if new == "Rejected" else "Describe the action taken")
    internal = st.checkbox("Internal only (hidden from the citizen)", key=f"{uid}_int")
    if actor.role == "Admin" and d["status"] in ("Acknowledged", "Reopened"):
        st.caption("To move to 'Assigned', assign a staff member in the Assign tab.")
    if st.button("Update status", type="primary", key=f"{uid}_btn"):
        run(lambda s: cs.change_status(s, actor, d["id"], new, remarks, internal),
            success=f"Status updated to {new}.", rerun=True)


def remark_panel(actor, d: dict, key: str) -> None:
    from utils.ui import run

    uid = f"{key}_{d['id']}_{len(d['history'])}"
    remark = st.text_area("Progress remark", key=f"{uid}_r", max_chars=2000, placeholder="Add a progress note or internal remark")
    internal = st.checkbox("Internal only (hidden from the citizen)", key=f"{uid}_i")
    if st.button("Add remark", key=f"{uid}_b"):
        run(lambda s: cs.add_remark(s, actor, d["id"], remark, internal), success="Remark added.", rerun=True)
