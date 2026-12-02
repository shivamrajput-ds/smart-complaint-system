import pandas as pd
import streamlit as st
from pydantic import ValidationError

from config.constants import ROLE_ADMIN, ROLE_STAFF, ROLES
from services import auth_service
from utils import session, ui
from utils.helpers import fmt_dt
from utils.validators import AdminCreateUserInput, format_validation_errors


def render() -> None:
    admin = session.require_role(ROLE_ADMIN)
    ui.page_header("Users & staff", "Create staff and administrator accounts and manage access")
    departments = ui.load(lambda s: auth_service.list_departments(s), [])
    dept_by_id = {d["id"]: d["name"] for d in departments}

    tab_list, tab_new = st.tabs(["All users", "Create account"])
    with tab_list:
        c1, c2 = st.columns([2, 1])
        search = c1.text_input("Search name or email", key="au_search")
        role = c2.selectbox("Role", [None] + ROLES, format_func=lambda v: v or "All roles", key="au_role")
        users = ui.load(lambda s: auth_service.list_users(s, admin, role=role, search=search), [])
        if not users:
            ui.empty_state("No users match your search.", "👤")
        else:
            st.dataframe(pd.DataFrame([{"Name": u["full_name"], "Email": u["email"], "Role": u["role"],
                                        "Department": u["department"] or "-", "Active": "Yes" if u["is_active"] else "No",
                                        "Joined": fmt_dt(u["created_at"], False), "Last login": fmt_dt(u["last_login_at"])} for u in users]),
                         hide_index=True, width="stretch")
            by_id = {u["id"]: u for u in users}
            uid = st.selectbox("Edit user", list(by_id), index=None, placeholder="Select a user to edit",
                               format_func=lambda i: f'{by_id[i]["full_name"]} ({by_id[i]["email"]})', key="au_pick")
            if uid:
                u = by_id[uid]
                with st.container(border=True):
                    a, b, c = st.columns(3)
                    new_role = a.selectbox("Role", ROLES, index=ROLES.index(u["role"]), key=f"ur{uid}")
                    ids = [None] + list(dept_by_id)
                    new_dept = b.selectbox("Department (staff)", ids, index=ids.index(u["department_id"]) if u["department_id"] in ids else 0,
                                           format_func=lambda i: dept_by_id.get(i, "None"), key=f"ud{uid}", disabled=new_role != ROLE_STAFF)
                    active = c.toggle("Account active", value=u["is_active"], key=f"ua{uid}")
                    if st.button("Save changes", type="primary", key=f"us{uid}"):
                        ui.run(lambda s: auth_service.update_user(s, admin, uid, role=new_role, is_active=active, department_id=new_dept),
                               success="User updated.", rerun=True)
                    st.markdown("**Reset password**")
                    pw = st.text_input("New password", type="password", key=f"up{uid}")
                    if st.button("Reset password", key=f"upb{uid}"):
                        ui.run(lambda s: auth_service.reset_password(s, admin, uid, pw), success="Password reset.")
    with tab_new:
        with st.form("au_create", clear_on_submit=False):
            a, b = st.columns(2)
            full_name = a.text_input("Full name")
            email = b.text_input("Email address")
            phone = a.text_input("Phone number")
            role = b.selectbox("Role", [ROLE_STAFF, ROLE_ADMIN, "User"])
            ids = [None] + list(dept_by_id)
            dept = a.selectbox("Department (staff only)", ids, format_func=lambda i: dept_by_id.get(i, "None"))
            address = b.text_input("Address")
            password = a.text_input("Temporary password", type="password")
            go = st.form_submit_button("Create account", type="primary")
        if go:
            try:
                data = AdminCreateUserInput(full_name=full_name, email=email, phone=phone, address=address,
                                            password=password, role=role, department_id=dept)
            except ValidationError as exc:
                for msg in format_validation_errors(exc):
                    st.error(msg)
            else:
                ok, _ = ui.run(lambda s: auth_service.admin_create_user(s, admin, data), success=f"{role} account created.")
                if ok:
                    st.success(f"{role} account created for {data.email}. Share the temporary password securely.")


render()
