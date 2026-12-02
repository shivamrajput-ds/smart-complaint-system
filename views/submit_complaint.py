import streamlit as st
from pydantic import ValidationError

from config.constants import CATEGORIES, PRIORITIES, ROLE_USER
from services import auth_service, complaint_service as cs
from services.duplicate_service import find_duplicates
from utils import session, ui
from utils.security import ALLOWED_EXTENSIONS
from utils.validators import ComplaintInput, format_validation_errors

PENDING = "pending_complaint"


def _create(user, payload: dict, files: list, duplicate_of: int | None) -> None:
    data = ComplaintInput(**payload)
    ok, result = ui.run(lambda s: cs.submit_complaint(s, user, data, files, duplicate_of), spinner="Submitting complaint...")
    if ok:
        st.session_state.pop(PENDING, None)
        st.session_state["form_nonce"] = st.session_state.get("form_nonce", 0) + 1  # resets the form widgets
        st.session_state["submitted_code"] = result["code"]
        st.rerun()


def render() -> None:
    user = session.require_role(ROLE_USER)
    ui.page_header("Submit a complaint", "Describe the issue clearly so it reaches the right department quickly")

    if code := st.session_state.pop("submitted_code", None):
        st.success(f"Complaint submitted. Your Complaint ID is **{code}** - keep it to track progress.")
        st.page_link("views/complaint_tracking.py", label="Track my complaints", icon=":material/search:")

    n = st.session_state.get("form_nonce", 0)
    departments = ui.load(lambda s: auth_service.list_departments(s), [])
    dept_by_id = {d["id"]: d["name"] for d in departments}

    left, right = st.columns([1.6, 1])
    with left:
        title = st.text_input("Complaint title", max_chars=200, key=f"t{n}", placeholder="e.g. Street light not working near the market")
        category = st.selectbox("Category", CATEGORIES, key=f"c{n}")
        recommended = ui.load(lambda s: cs.recommend_department(s, category), None)
        dept_choice = st.selectbox(
            "Department", [None] + list(dept_by_id), key=f"d{n}",
            format_func=lambda i: f"Auto-select (recommended: {dept_by_id.get(recommended, 'General Administration')})" if i is None else dept_by_id[i])
        priority = st.select_slider("Priority", PRIORITIES, value="Medium", key=f"p{n}")
        location = st.text_input("Location", max_chars=200, key=f"l{n}", placeholder="Street / landmark / area")
        description = st.text_area("Description", height=170, max_chars=4000, key=f"ds{n}",
                                   placeholder="What happened, since when, and how it affects you (minimum 20 characters).")
        uploads = st.file_uploader(f"Attachments (optional, {', '.join(ALLOWED_EXTENSIONS)})", accept_multiple_files=True,
                                   type=ALLOWED_EXTENSIONS, key=f"f{n}")
        submit = st.button("Submit complaint", type="primary")

    with right:
        st.markdown("**Before you submit**")
        st.markdown("- A unique Complaint ID is generated automatically.\n- The department is suggested from the category by a simple rule; you can override it.\n"
                    "- Similar open complaints are checked to avoid duplicates.\n- Higher priorities have shorter response deadlines.")

    if submit:
        payload = dict(title=title, description=description, category=category, department_id=dept_choice,
                       priority=priority, location=location)
        try:
            ComplaintInput(**payload)
        except ValidationError as exc:
            for msg in format_validation_errors(exc):
                st.error(msg)
            return
        files = [(f.name, f.getvalue()) for f in (uploads or [])]
        dups = ui.load(lambda s: find_duplicates(s, title=title, description=description, category=category,
                                                 location=location, user_id=user.id), [])
        if dups:
            st.session_state[PENDING] = {"payload": payload, "files": files, "dups": dups}
        else:
            _create(user, payload, files, None)

    pending = st.session_state.get(PENDING)
    if pending:
        st.warning("Similar complaints already exist. Please check before submitting another one.")
        for d in pending["dups"]:
            who = f"your complaint **{d['title']}**" if d["own"] else "a complaint reported by another citizen"
            st.markdown(f"- `{d['code']}` - {who} (status: {d['status']}, location: {d['location']}, similarity {d['score']:.0%})")
        c1, c2, _ = st.columns([1, 1, 2])
        if c1.button("Submit anyway", type="primary"):
            _create(user, pending["payload"], pending["files"], pending["dups"][0]["id"])
        if c2.button("Cancel"):
            st.session_state.pop(PENDING, None)
            st.rerun()


render()
