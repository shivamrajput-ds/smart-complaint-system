"""Headless UI smoke tests (Streamlit AppTest). In-memory SQLite stands in for SQL Server in tests only."""
import pytest
from pathlib import Path
import streamlit as st
from sqlalchemy import create_engine, event
from sqlalchemy.pool import StaticPool
from streamlit.testing.v1 import AppTest

import database.connection as conn
import database.init_db as init_db
from config.constants import ROLE_ADMIN, ROLE_STAFF
from services import auth_service as auth
from database.connection import session_scope
from utils.validators import AdminCreateUserInput, RegisterInput

TIMEOUT = 60


@pytest.fixture()
def env(monkeypatch):
    eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    event.listen(eng, "connect", lambda c, _: c.execute("PRAGMA foreign_keys=ON"))
    monkeypatch.setattr(conn, "_engine", eng)
    monkeypatch.setattr(conn, "_session_factory", None)
    monkeypatch.setattr(init_db, "create_database_if_missing", lambda: False)
    st.cache_resource.clear()
    init_db.initialize_database()
    yield eng
    st.cache_resource.clear()


def new_app(user=None):
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=TIMEOUT)
    if user:
        at.session_state["auth_user"] = user
    return at


def _reg(email, name):
    return dict(full_name=name, email=email, phone="9876543210", password="Passw0rd!", address="12 Main Road, Dehradun")


def users():
    with session_scope() as s:
        admin = auth.authenticate(s, "admin@complaintportal.in", "Admin@12345")
        staff = auth.admin_create_user(s, admin, AdminCreateUserInput(**_reg("staff@x.com", "Staff One"), role=ROLE_STAFF, department_id=1))
        cit = auth.register_user(s, RegisterInput(**_reg("cit@x.com", "Asha Verma")))
    return admin, staff, cit


def test_login_page_and_login(env):
    at = new_app().run()
    assert not at.exception
    at.text_input[0].set_value("admin@complaintportal.in")
    at.text_input[1].set_value("wrong")
    at.button[0].click().run()
    assert any("Invalid email" in e.value for e in at.error)
    at.text_input[1].set_value("Admin@12345")
    at.button[0].click().run()
    assert not at.exception and any("Administration dashboard" in h.body for h in at.markdown)


def test_register_creates_user_role_only(env):
    at = new_app().run()
    at.switch_page("views/register.py").run()
    for w, v in zip(at.text_input, ["Ravi Kumar", "ravi@x.com", "9876501234"]):
        w.set_value(v)
    at.text_area[0].set_value("45 Park Street, Dehradun")
    at.text_input[3].set_value("Passw0rd!"); at.text_input[4].set_value("Passw0rd!")
    at.button[0].click().run()
    assert not at.exception and any("Account created" in s.value for s in at.success)
    with session_scope() as s:
        assert auth.authenticate(s, "ravi@x.com", "Passw0rd!").role == "User"


def test_citizen_journey(env):
    admin, staff, cit = users()
    at = new_app(cit).run()
    assert not at.exception
    at.switch_page("views/submit_complaint.py").run()
    assert not at.exception
    at.text_input[0].set_value("Street light not working")
    at.text_input[1].set_value("Main Market, Dehradun")
    at.text_area[0].set_value("The street light near the main market has been off for three days now.")
    [b for b in at.button if b.label == "Submit complaint"][0].click().run()
    assert not at.exception, at.exception
    assert any("Your Complaint ID is" in s.value for s in at.success)
    at.switch_page("views/complaint_tracking.py").run()
    assert not at.exception
    at.selectbox(key="mc_pick").set_value(1).run()
    assert not at.exception and any("CMP-" in m.value for m in at.markdown)
    at.switch_page("views/notifications.py").run()
    assert not at.exception


def test_admin_and_staff_pages_render(env):
    admin, staff, cit = users()
    from services import complaint_service as cs, assignment_service as asg
    from utils.validators import ComplaintInput
    with session_scope() as s:
        cid = cs.submit_complaint(s, cit, ComplaintInput(title="Water leakage on road", description="Main pipeline is leaking since morning and the road is flooded.",
                                                        category="Water Supply", priority="High", location="Rajpur Road"))["id"]
        asg.assign_staff(s, admin, cid, staff.id)
    at = new_app(admin).run()
    assert not at.exception
    for page in ["admin_analytics", "admin_complaints", "admin_users", "notifications", "account"]:
        at.switch_page(f"views/{page}.py").run()
        assert not at.exception, (page, at.exception)
    at.switch_page("views/admin_complaints.py").run()
    at.selectbox(key="ac_pick").set_value(1).run()
    assert not at.exception
    sat = new_app(staff).run()
    assert not sat.exception
    sat.selectbox(key="st_pick").set_value(1).run()
    assert not sat.exception, sat.exception


def test_role_guard_blocks_wrong_role(env):
    admin, staff, cit = users()
    at = new_app(cit).run()
    # Layer 1: admin pages are not even registered in a citizen's navigation.
    with pytest.raises(ValueError):
        at.switch_page("views/admin_users.py")
    # Layer 2: if a view were executed directly, its own role guard stops it.
    root = Path(__file__).resolve().parent.parent
    for view in ["admin_users", "admin_complaints", "admin_dashboard", "staff_dashboard"]:
        direct = AppTest.from_file(str(root / "views" / f"{view}.py"), default_timeout=TIMEOUT)
        direct.session_state["auth_user"] = cit
        direct.run()
        assert any("not authorised" in e.value for e in direct.error), view
    anon = AppTest.from_file(str(root / "views" / "user_dashboard.py"), default_timeout=TIMEOUT).run()
    assert any("not authorised" in e.value for e in anon.error)


def test_seed_demo_script_runs(env, monkeypatch):
    import sys
    import database.seed_demo as seed_demo
    monkeypatch.setattr(sys, "argv", ["seed"])
    seed_demo.seed()
    from services import analytics_service as an
    with session_scope() as s:
        df = an.complaints_frame(s)
    assert len(df) == 30 and df["status"].nunique() >= 4 and not an.monthly_trend(df).empty
    k = an.kpis(df)
    assert k["resolved"] > 0 and k["avg_resolution_hours"] is not None


def test_startup_error_screen_when_sql_server_unreachable(monkeypatch):
    """No patching: the real SQL Server connection fails here, and the app must explain it, not crash."""
    monkeypatch.setattr(conn, "_engine", None)
    monkeypatch.setattr(conn, "_session_factory", None)
    st.cache_resource.clear()
    at = new_app().run()
    assert not at.exception
    assert any("Cannot start the application" in m.value for m in at.markdown)
    assert at.code and at.button  # real error text + Retry button
