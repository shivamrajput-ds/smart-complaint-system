"""Complaint lifecycle: submission, workflow transitions, history, queries."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, aliased

from config.constants import (
    CATEGORY_DEPARTMENT, FINAL_STATUSES, MAX_REOPENS, OPEN_STATUSES, PRIORITY_RANK, REMARKS_REQUIRED,
    REOPEN_WINDOW_DAYS, ROLE_ADMIN, ROLE_STAFF, ROLE_USER, S_ACKNOWLEDGED, S_ASSIGNED, S_CLOSED,
    S_IN_PROGRESS, S_REJECTED, S_REOPENED, S_RESOLVED, S_SUBMITTED, SLA_HOURS, STATUSES, TRANSITIONS,
)
from config.settings import get_settings
from database.models import (
    Complaint, ComplaintAssignment, ComplaintAttachment, ComplaintHistory, Department, User,
)
from services import notification_service as notes
from services.auth_service import SessionUser, require_role
from services.exceptions import NotFoundError, PermissionDenied, ServiceError, ValidationFailure
from utils.helpers import generate_complaint_code, utcnow
from utils.security import UploadError, validate_upload
from utils.validators import ComplaintInput


# ------------------------------------------------------------------ helpers
def recommend_department(session: Session, category: str) -> int | None:
    """Rule-based: category -> department (not AI)."""
    name = CATEGORY_DEPARTMENT.get(category)
    return session.scalar(select(Department.id).where(Department.name == name)) if name else None


def record_history(session: Session, complaint: Complaint, previous: str | None, new: str,
                   actor_id: int, remarks: str | None = None, internal: bool = False) -> None:
    session.add(ComplaintHistory(
        complaint_id=complaint.id, previous_status=previous, new_status=new,
        updated_by=actor_id, remarks=remarks, is_internal=internal,
    ))


def get_complaint(session: Session, complaint_id: int, lock: bool = False) -> Complaint:
    q = select(Complaint).where(Complaint.id == complaint_id)
    if lock:
        q = q.with_for_update()
    c = session.execute(q).scalar_one_or_none()
    if c is None:
        raise NotFoundError("Complaint not found.")
    return c


def active_assignment(session: Session, complaint_id: int) -> ComplaintAssignment | None:
    return session.scalar(select(ComplaintAssignment).where(
        ComplaintAssignment.complaint_id == complaint_id, ComplaintAssignment.is_active == True))  # noqa: E712


def _staff_ever_assigned(session: Session, complaint_id: int, staff_id: int) -> bool:
    return session.scalar(select(ComplaintAssignment.id).where(
        ComplaintAssignment.complaint_id == complaint_id, ComplaintAssignment.staff_id == staff_id).limit(1)) is not None


def can_view(session: Session, actor: SessionUser, c: Complaint) -> bool:
    if actor.role == ROLE_ADMIN:
        return True
    if actor.role == ROLE_USER:
        return c.user_id == actor.id
    if actor.role == ROLE_STAFF:
        return _staff_ever_assigned(session, c.id, actor.id)
    return False


def reopen_eligibility(c: Complaint) -> tuple[bool, str]:
    if c.status != S_RESOLVED:
        return False, "Only resolved complaints can be reopened."
    if c.reopen_count >= MAX_REOPENS:
        return False, f"This complaint has already been reopened {MAX_REOPENS} times."
    if c.resolved_at and utcnow() - c.resolved_at > timedelta(days=REOPEN_WINDOW_DAYS):
        return False, f"The {REOPEN_WINDOW_DAYS}-day reopen window has passed. Please submit a new complaint."
    return True, ""


def available_transitions(session: Session, actor: SessionUser, c: Complaint) -> list[str]:
    """Statuses the actor may move this complaint to right now."""
    options = TRANSITIONS.get(c.status, [])
    if actor.role == ROLE_ADMIN:
        # 'Assigned' is reached only through assigning staff (see assignment_service).
        return [s for s in options if s != S_ASSIGNED]
    if actor.role == ROLE_STAFF:
        asg = active_assignment(session, c.id)
        if asg is None or asg.staff_id != actor.id:
            return []
        allowed = {(S_ASSIGNED, S_IN_PROGRESS), (S_IN_PROGRESS, S_RESOLVED), (S_REOPENED, S_IN_PROGRESS)}
        return [s for s in options if (c.status, s) in allowed]
    if actor.role == ROLE_USER and c.user_id == actor.id and c.status == S_RESOLVED:
        out = [S_CLOSED]
        if reopen_eligibility(c)[0]:
            out.append(S_REOPENED)
        return out
    return []


# --------------------------------------------------------------- submission
def submit_complaint(session: Session, actor: SessionUser, data: ComplaintInput,
                     attachments: list[tuple[str, bytes]] | None = None,
                     possible_duplicate_of: int | None = None) -> dict:
    require_role(actor, ROLE_USER)
    attachments = attachments or []
    if len(attachments) > get_settings().max_attachments:
        raise ValidationFailure(f"You can attach at most {get_settings().max_attachments} files.")
    try:
        files = [validate_upload(n, b) for n, b in attachments]
    except UploadError as exc:
        raise ValidationFailure(str(exc)) from None

    dept_id = data.department_id or recommend_department(session, data.category)
    if dept_id is not None and session.get(Department, dept_id) is None:
        raise ValidationFailure("Selected department does not exist.")

    code = generate_complaint_code()
    for _ in range(5):
        if session.scalar(select(Complaint.id).where(Complaint.complaint_code == code)) is None:
            break
        code = generate_complaint_code()

    now = utcnow()
    c = Complaint(
        complaint_code=code, user_id=actor.id, title=data.title, description=data.description,
        category=data.category, department_id=dept_id, priority=data.priority, status=S_SUBMITTED,
        location=data.location, due_at=now + timedelta(hours=SLA_HOURS[data.priority]),
        possible_duplicate_of_id=possible_duplicate_of, created_at=now,
    )
    session.add(c)
    session.flush()
    record_history(session, c, None, S_SUBMITTED, actor.id, "Complaint submitted.")
    for f in files:
        session.add(ComplaintAttachment(
            complaint_id=c.id, original_filename=f.filename, content_type=f.content_type,
            file_size=f.size, file_data=f.data, uploaded_by=actor.id))
    notes.notify(session, actor.id, f"Your complaint {c.complaint_code} was submitted successfully.", c.id)
    notes.notify_admins(session, f"New {c.priority} priority complaint {c.complaint_code}: {c.title[:80]}", c.id)
    return {"id": c.id, "code": c.complaint_code}


# --------------------------------------------------------------- transitions
def change_status(session: Session, actor: SessionUser, complaint_id: int, new_status: str,
                  remarks: str | None = None, internal: bool = False) -> None:
    c = get_complaint(session, complaint_id, lock=True)
    if not can_view(session, actor, c):
        raise PermissionDenied("You do not have access to this complaint.")
    remarks = (remarks or "").strip() or None
    if new_status not in STATUSES:
        raise ValidationFailure("Unknown status.")
    if new_status not in available_transitions(session, actor, c):
        raise PermissionDenied(f"You cannot move this complaint from '{c.status}' to '{new_status}'.")
    if new_status in REMARKS_REQUIRED and not remarks:
        raise ValidationFailure({S_REJECTED: "A reason is required to reject a complaint.",
                                 S_RESOLVED: "Please describe how the complaint was resolved.",
                                 S_REOPENED: "Please explain why the complaint should be reopened."}[new_status])
    if new_status == S_IN_PROGRESS and active_assignment(session, c.id) is None:
        raise ValidationFailure("Assign a staff member before moving the complaint to In Progress.")

    prev, now = c.status, utcnow()
    c.status = new_status
    if new_status == S_RESOLVED:
        c.resolved_at = now
    elif new_status == S_CLOSED:
        c.closed_at = now
        c.resolved_at = c.resolved_at or now
    elif new_status == S_REOPENED:
        c.reopen_count += 1
        c.resolved_at = c.closed_at = None
        c.due_at = now + timedelta(hours=SLA_HOURS[c.priority])
    elif new_status == S_REJECTED:
        c.rejection_reason = remarks
        c.closed_at = now
    record_history(session, c, prev, new_status, actor.id, remarks, internal)

    msg = f"Complaint {c.complaint_code} is now '{new_status}'."
    if actor.id != c.user_id:
        notes.notify(session, c.user_id, msg, c.id)
    if new_status == S_REOPENED:
        notes.notify_admins(session, f"Complaint {c.complaint_code} was reopened.", c.id, exclude=actor.id)
        asg = active_assignment(session, c.id)
        if asg:
            notes.notify(session, asg.staff_id, f"Complaint {c.complaint_code} was reopened.", c.id)
    elif new_status == S_RESOLVED:
        notes.notify_admins(session, f"{actor.full_name} resolved {c.complaint_code}.", c.id, exclude=actor.id)


def reopen_complaint(session: Session, actor: SessionUser, complaint_id: int, reason: str) -> None:
    change_status(session, actor, complaint_id, S_REOPENED, reason)


def add_remark(session: Session, actor: SessionUser, complaint_id: int, remarks: str, internal: bool = False) -> None:
    c = get_complaint(session, complaint_id, lock=True)
    remarks = (remarks or "").strip()
    if not remarks:
        raise ValidationFailure("Remark cannot be empty.")
    if len(remarks) > 2000:
        raise ValidationFailure("Remark is too long (max 2000 characters).")
    if actor.role == ROLE_STAFF:
        asg = active_assignment(session, c.id)
        if asg is None or asg.staff_id != actor.id:
            raise PermissionDenied("You can only comment on complaints assigned to you.")
    elif actor.role != ROLE_ADMIN:
        raise PermissionDenied("You are not authorised to add remarks.")
    record_history(session, c, c.status, c.status, actor.id, remarks, internal)
    if not internal and actor.id != c.user_id:
        notes.notify(session, c.user_id, f"New update on {c.complaint_code}.", c.id)


# ------------------------------------------------------------------ queries
_PRIORITY_ORDER = case(*[(Complaint.priority == p, r) for p, r in PRIORITY_RANK.items()], else_=9)


def list_complaints(session: Session, actor: SessionUser, *, scope: str = "default", search: str | None = None,
                    statuses: list[str] | None = None, priority: str | None = None, category: str | None = None,
                    department_id: int | None = None, staff_id: int | None = None, overdue_only: bool = False,
                    sort: str = "priority", limit: int = 1000) -> list[dict]:
    """Role-scoped complaint list. scope='handled' (Staff) = previously handled complaints."""
    Owner, StaffU, Asg, C2 = aliased(User), aliased(User), aliased(ComplaintAssignment), aliased(Complaint)
    q = (
        select(Complaint, Department.name.label("department"), Owner.full_name.label("owner"),
               StaffU.full_name.label("staff_name"), Asg.staff_id.label("staff_id"))
        .join(Owner, Owner.id == Complaint.user_id)
        .outerjoin(Department, Department.id == Complaint.department_id)
        .outerjoin(Asg, and_(Asg.complaint_id == Complaint.id, Asg.is_active == True))  # noqa: E712
        .outerjoin(StaffU, StaffU.id == Asg.staff_id)
    )
    if actor.role == ROLE_USER:
        q = q.where(Complaint.user_id == actor.id)
    elif actor.role == ROLE_STAFF:
        if scope == "handled":
            handled = (select(ComplaintAssignment.complaint_id)
                       .join(C2, C2.id == ComplaintAssignment.complaint_id)
                       .where(ComplaintAssignment.staff_id == actor.id,
                              or_(ComplaintAssignment.is_active == False, C2.status.in_(FINAL_STATUSES))))  # noqa: E712
            q = q.where(Complaint.id.in_(handled))
        else:
            q = q.where(Asg.staff_id == actor.id, Complaint.status.in_(OPEN_STATUSES))
    elif actor.role != ROLE_ADMIN:
        raise PermissionDenied("Not authorised.")

    if search:
        s = search.strip().lower()
        if s:
            q = q.where(or_(func.lower(Complaint.complaint_code).contains(s, autoescape=True),
                            func.lower(Complaint.title).contains(s, autoescape=True),
                            func.lower(Owner.full_name).contains(s, autoescape=True)))
    if statuses:
        q = q.where(Complaint.status.in_(statuses))
    if priority:
        q = q.where(Complaint.priority == priority)
    if category:
        q = q.where(Complaint.category == category)
    if department_id:
        q = q.where(Complaint.department_id == department_id)
    if staff_id and actor.role == ROLE_ADMIN:
        q = q.where(Asg.staff_id == staff_id)
    now = utcnow()
    if overdue_only:
        q = q.where(Complaint.status.in_(OPEN_STATUSES), Complaint.due_at < now)
    q = q.order_by(Complaint.created_at.desc() if sort == "newest"
                   else Complaint.created_at.asc() if sort == "oldest"
                   else _PRIORITY_ORDER, Complaint.due_at.asc(), Complaint.id).limit(limit)

    out = []
    for c, dept, owner, staff_name, sid in session.execute(q):
        out.append({
            "id": c.id, "code": c.complaint_code, "title": c.title, "category": c.category,
            "department": dept, "priority": c.priority, "status": c.status, "location": c.location,
            "created_at": c.created_at, "due_at": c.due_at, "resolved_at": c.resolved_at,
            "owner": owner, "assigned_to": staff_name, "staff_id": sid,
            "is_overdue": bool(c.status in OPEN_STATUSES and c.due_at and c.due_at < now),
            "possible_duplicate": c.possible_duplicate_of_id is not None,
        })
    return out


def get_complaint_detail(session: Session, actor: SessionUser, complaint_id: int) -> dict:
    c = get_complaint(session, complaint_id)
    if not can_view(session, actor, c):
        raise PermissionDenied("You do not have access to this complaint.")
    owner = session.get(User, c.user_id)
    dept = session.get(Department, c.department_id) if c.department_id else None
    asg = active_assignment(session, c.id)
    staff = session.get(User, asg.staff_id) if asg else None
    privileged = actor.role in (ROLE_ADMIN, ROLE_STAFF)

    hq = (select(ComplaintHistory, User.full_name, User.role)
          .join(User, User.id == ComplaintHistory.updated_by)
          .where(ComplaintHistory.complaint_id == c.id)
          .order_by(ComplaintHistory.created_at, ComplaintHistory.id))
    if not privileged:
        hq = hq.where(ComplaintHistory.is_internal == False)  # noqa: E712
    history = [{"previous_status": h.previous_status, "new_status": h.new_status, "updated_by": n, "role": r,
                "remarks": h.remarks, "is_internal": h.is_internal, "created_at": h.created_at}
               for h, n, r in session.execute(hq)]

    atts = session.execute(select(
        ComplaintAttachment.id, ComplaintAttachment.original_filename, ComplaintAttachment.content_type,
        ComplaintAttachment.file_size).where(ComplaintAttachment.complaint_id == c.id)).all()
    can_reopen, reopen_msg = (reopen_eligibility(c) if actor.role == ROLE_USER and c.user_id == actor.id else (False, ""))
    now = utcnow()
    return {
        "id": c.id, "code": c.complaint_code, "title": c.title, "description": c.description,
        "category": c.category, "priority": c.priority, "status": c.status, "location": c.location,
        "department": dept.name if dept else None, "department_id": c.department_id,
        "created_at": c.created_at, "due_at": c.due_at, "resolved_at": c.resolved_at, "closed_at": c.closed_at,
        "reopen_count": c.reopen_count, "rejection_reason": c.rejection_reason,
        "is_overdue": bool(c.status in OPEN_STATUSES and c.due_at and c.due_at < now),
        "possible_duplicate_of_id": c.possible_duplicate_of_id,
        "owner_name": owner.full_name,
        "owner_contact": ({"email": owner.email, "phone": owner.phone, "address": owner.address} if privileged else None),
        "assigned_to": staff.full_name if staff else None, "assigned_staff_id": staff.id if staff else None,
        "history": history,
        "attachments": [{"id": a.id, "filename": a.original_filename, "content_type": a.content_type, "size": a.file_size} for a in atts],
        "allowed_transitions": available_transitions(session, actor, c),
        "can_reopen": can_reopen, "reopen_message": reopen_msg,
    }


def get_attachment(session: Session, actor: SessionUser, attachment_id: int) -> tuple[str, str, bytes]:
    att = session.get(ComplaintAttachment, attachment_id)
    if att is None:
        raise NotFoundError("Attachment not found.")
    c = get_complaint(session, att.complaint_id)
    if not can_view(session, actor, c):
        raise PermissionDenied("You do not have access to this attachment.")
    return att.original_filename, att.content_type, att.file_data
