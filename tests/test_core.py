import pytest
from pydantic import ValidationError

from config.constants import *
from services import assignment_service as asg, auth_service as auth, complaint_service as cs
from services import analytics_service as an, notification_service as notes
from services.duplicate_service import find_duplicates
from services.exceptions import *
from utils.security import UploadError, hash_password, validate_upload, verify_password
from utils.validators import AdminCreateUserInput, ComplaintInput, RegisterInput

PDF = b"%PDF-1.4 test"


def reg(email="u@x.com", name="Asha Verma"):
    return RegisterInput(full_name=name, email=email, phone="9876543210", password="Passw0rd!", address="12 Main Road, Dehradun")


def make_users(s):

    from database.models import User
    a = User(full_name="Admin", email="admin@x.com", phone="9999999999", address="HQ", role=ROLE_ADMIN, password_hash=hash_password("Passw0rd!"))
    s.add(a); s.flush()
    admin = auth.SessionUser(a.id, a.full_name, a.email, ROLE_ADMIN)
    staff = auth.admin_create_user(s, admin, AdminCreateUserInput(**reg("s@x.com", "Staff One").model_dump(), role=ROLE_STAFF, department_id=1))
    user = auth.register_user(s, reg())
    return admin, staff, user


def complaint(title="Street light not working near market", desc="The street light near the main market has been off for three days and the road is dark.", **kw):
    return ComplaintInput(title=title, description=desc, category=kw.get("category", "Electricity"), priority=kw.get("priority", "Medium"), location=kw.get("location", "Main Market, Dehradun"))


# ---------------- security / validation
def test_password_hash_roundtrip():
    h = hash_password("Passw0rd!")
    assert verify_password("Passw0rd!", h) and not verify_password("wrong", h) and h != "Passw0rd!"


def test_registration_validation():
    with pytest.raises(ValidationError):
        RegisterInput(full_name="A", email="bad", phone="1", password="weak", address="x")
    assert reg().email == "u@x.com"


def test_upload_validation():
    assert validate_upload("../../evil/report.pdf", PDF).filename == "report.pdf"
    for name, data in [("a.exe", b"MZ"), ("a.pdf", b"not a pdf"), ("a.png", b""), ("a.pdf", PDF + b"0" * 6_000_000)]:
        with pytest.raises(UploadError):
            validate_upload(name, data)


# ---------------- auth


def test_auth_flow(session):
    admin, staff, user = make_users(session)
    assert user.role == ROLE_USER and staff.role == ROLE_STAFF
    with pytest.raises(ValidationFailure):
        auth.register_user(session, reg())  # duplicate email
    assert auth.authenticate(session, "U@X.com", "Passw0rd!").id == user.id
    for _ in range(MAX_FAILED_LOGINS):
        with pytest.raises(AuthError):
            auth.authenticate(session, "u@x.com", "bad")
    with pytest.raises(AuthError, match="Too many"):
        auth.authenticate(session, "u@x.com", "Passw0rd!")
    with pytest.raises(AuthError):
        auth.authenticate(session, "nobody@x.com", "x")
    with pytest.raises(PermissionDenied):
        auth.admin_create_user(session, user, AdminCreateUserInput(**reg("n@x.com").model_dump(), role=ROLE_ADMIN))
    with pytest.raises(ValidationFailure):
        auth.update_user(session, admin, admin.id, role=ROLE_USER, is_active=True, department_id=None)


# ---------------- workflow
def test_full_lifecycle_and_history(session):
    admin, staff, user = make_users(session)
    r = cs.submit_complaint(session, user, complaint(), [("p.pdf", PDF)])
    cid = r["id"]
    assert r["code"].startswith("CMP-")
    d = cs.get_complaint_detail(session, user, cid)
    assert d["status"] == S_SUBMITTED and d["department"] == "Electricity Department" and len(d["attachments"]) == 1

    asg.assign_staff(session, admin, cid, staff.id, "please check")
    assert cs.get_complaint_detail(session, admin, cid)["status"] == S_ASSIGNED
    with pytest.raises(PermissionDenied):
        cs.change_status(session, user, cid, S_IN_PROGRESS)
    cs.change_status(session, staff, cid, S_IN_PROGRESS, "on site")
    with pytest.raises(ValidationFailure):
        cs.change_status(session, staff, cid, S_RESOLVED, "")
    cs.change_status(session, staff, cid, S_RESOLVED, "Replaced the lamp")
    assert cs.get_complaint_detail(session, user, cid)["can_reopen"]
    cs.reopen_complaint(session, user, cid, "Light is off again")
    d = cs.get_complaint_detail(session, user, cid)
    assert d["status"] == S_REOPENED and d["reopen_count"] == 1
    cs.change_status(session, staff, cid, S_IN_PROGRESS)
    cs.change_status(session, staff, cid, S_RESOLVED, "Fixed wiring")
    cs.change_status(session, user, cid, S_CLOSED)
    hist = [(h["previous_status"], h["new_status"]) for h in cs.get_complaint_detail(session, user, cid)["history"]]
    assert hist[0] == (None, S_SUBMITTED) and hist[-1] == (S_RESOLVED, S_CLOSED)
    assert (S_SUBMITTED, S_ACKNOWLEDGED) in hist
    with pytest.raises(PermissionDenied):
        cs.change_status(session, admin, cid, S_REOPENED)  # closed is terminal


def test_reject_needs_reason_and_internal_remarks_hidden(session):
    admin, staff, user = make_users(session)
    cid = cs.submit_complaint(session, user, complaint())["id"]
    with pytest.raises(ValidationFailure):
        cs.change_status(session, admin, cid, S_REJECTED, " ")
    cs.add_remark(session, admin, cid, "SECRET internal note", internal=True)
    cs.change_status(session, admin, cid, S_REJECTED, "Out of jurisdiction")
    assert not any(h["remarks"] and "SECRET" in h["remarks"] for h in cs.get_complaint_detail(session, user, cid)["history"])
    assert any(h["remarks"] and "SECRET" in h["remarks"] for h in cs.get_complaint_detail(session, admin, cid)["history"])


def test_access_control(session):
    admin, staff, user = make_users(session)
    other = auth.register_user(session, reg("o@x.com", "Other Person"))
    cid = cs.submit_complaint(session, user, complaint())["id"]
    with pytest.raises(PermissionDenied):
        cs.get_complaint_detail(session, other, cid)
    with pytest.raises(PermissionDenied):
        cs.get_complaint_detail(session, staff, cid)  # not assigned
    assert cs.list_complaints(session, other) == []
    with pytest.raises(PermissionDenied):
        cs.submit_complaint(session, admin, complaint())
    asg.assign_staff(session, admin, cid, staff.id)
    assert len(cs.list_complaints(session, staff)) == 1
    assert cs.get_complaint_detail(session, staff, cid)["owner_contact"]["email"] == "u@x.com"
    assert cs.get_complaint_detail(session, user, cid)["owner_contact"] is None
    with pytest.raises(PermissionDenied):
        asg.assign_staff(session, staff, cid, staff.id)
    # reassign keeps one active assignment
    staff2 = auth.admin_create_user(session, admin, AdminCreateUserInput(**reg("s2@x.com", "Staff Two").model_dump(), role=ROLE_STAFF))
    asg.assign_staff(session, admin, cid, staff2.id)
    assert cs.list_complaints(session, staff) == [] and len(cs.list_complaints(session, staff, scope="handled")) == 1
    assert len(cs.list_complaints(session, staff2)) == 1


def test_priority_sort_sla_and_filters(session):
    admin, staff, user = make_users(session)
    for t, p in [("Low issue number one here", "Low"), ("Critical issue number two", "Critical"), ("High issue number three", "High")]:
        cs.submit_complaint(session, user, complaint(title=t, priority=p, desc="x" * 30 + t))
    order = [c["priority"] for c in cs.list_complaints(session, admin)]
    assert order == ["Critical", "High", "Low"]
    cid = cs.list_complaints(session, admin, priority="Low")[0]["id"]
    before = cs.get_complaint_detail(session, admin, cid)["due_at"]
    asg.set_priority(session, admin, cid, "Critical")
    assert cs.get_complaint_detail(session, admin, cid)["due_at"] < before
    assert len(cs.list_complaints(session, admin, search="CMP-")) == 3
    assert len(cs.list_complaints(session, admin, search="%")) == 0  # wildcard escaped


def test_duplicate_detection(session):
    admin, staff, user = make_users(session)
    cs.submit_complaint(session, user, complaint())
    cs.submit_complaint(session, user, complaint(title="Garbage not collected", desc="Garbage has not been collected from our lane for a week.", category="Sanitation", location="Lane 4"))
    hits = find_duplicates(session, title="Street light is not working", description="Street light near main market is off for days, road very dark.",
                           category="Electricity", location="Main Market", user_id=user.id)
    assert hits and hits[0]["score"] >= 0.5 and hits[0]["own"]
    assert find_duplicates(session, title="Water pipe burst", description="Pipe burst flooding street badly since morning",
                           category="Electricity", location="Elsewhere", user_id=user.id) == []


def test_analytics_and_notifications(session):
    admin, staff, user = make_users(session)
    cid = cs.submit_complaint(session, user, complaint(priority="Critical"))["id"]
    asg.assign_staff(session, admin, cid, staff.id)
    cs.change_status(session, staff, cid, S_IN_PROGRESS)
    cs.change_status(session, staff, cid, S_RESOLVED, "done")
    df = an.complaints_frame(session)
    k = an.kpis(df)
    assert k["total"] == 1 and k["resolved"] == 1 and k["critical"] == 1 and k["sla_compliance_pct"] == 100
    assert not an.monthly_trend(df).empty and an.insights(df)
    assert an.kpis(an.complaints_frame(session, user_id=999))["total"] == 0
    assert notes.unread_count(session, user.id) >= 3
    notes.mark_all_read(session, user.id)
    assert notes.unread_count(session, user.id) == 0
