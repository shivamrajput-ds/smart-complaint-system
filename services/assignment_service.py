"""Admin-only routing actions: assign staff, assign department, change priority."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from config.constants import (
    FINAL_STATUSES, PRIORITIES, ROLE_ADMIN, ROLE_STAFF, S_ACKNOWLEDGED, S_ASSIGNED, S_IN_PROGRESS,
    S_SUBMITTED, SLA_HOURS,
)
from database.models import ComplaintAssignment, Department, User
from services import notification_service as notes
from services.auth_service import SessionUser, require_role
from services.complaint_service import active_assignment, get_complaint, record_history
from services.exceptions import NotFoundError, ValidationFailure


def list_assignable_staff(session: Session, actor: SessionUser, department_id: int | None = None) -> list[dict]:
    require_role(actor, ROLE_ADMIN)
    q = (select(User, Department.name).outerjoin(Department, Department.id == User.department_id)
         .where(User.role == ROLE_STAFF, User.is_active == True).order_by(User.full_name))  # noqa: E712
    rows = [{"id": u.id, "name": u.full_name, "department": d, "department_id": u.department_id}
            for u, d in session.execute(q)]
    if department_id:  # same-department staff first
        rows.sort(key=lambda r: (r["department_id"] != department_id, r["name"]))
    return rows


def assign_staff(session: Session, actor: SessionUser, complaint_id: int, staff_id: int, remarks: str | None = None) -> None:
    require_role(actor, ROLE_ADMIN)
    c = get_complaint(session, complaint_id, lock=True)
    if c.status in FINAL_STATUSES:
        raise ValidationFailure(f"A {c.status.lower()} complaint cannot be assigned.")
    staff = session.get(User, staff_id)
    if staff is None or staff.role != ROLE_STAFF or not staff.is_active:
        raise NotFoundError("Selected staff member is not available.")
    remarks = (remarks or "").strip() or None

    current = active_assignment(session, c.id)
    if current and current.staff_id == staff_id:
        raise ValidationFailure("This complaint is already assigned to that staff member.")

    if current:  # deactivate first so the one-active-assignment unique index is never violated
        session.execute(update(ComplaintAssignment).where(ComplaintAssignment.id == current.id).values(is_active=False))
        session.flush()
    session.add(ComplaintAssignment(complaint_id=c.id, staff_id=staff_id, assigned_by=actor.id, remarks=remarks))

    if c.status == S_SUBMITTED:  # auto-acknowledge so the lifecycle stays complete
        record_history(session, c, S_SUBMITTED, S_ACKNOWLEDGED, actor.id, "Acknowledged on assignment.")
        c.status = S_ACKNOWLEDGED
    if c.status in (S_IN_PROGRESS, S_ASSIGNED):  # reassignment keeps the status
        record_history(session, c, c.status, c.status, actor.id, f"Reassigned to {staff.full_name}. {remarks or ''}".strip())
    else:
        record_history(session, c, c.status, S_ASSIGNED, actor.id, f"Assigned to {staff.full_name}. {remarks or ''}".strip())
        c.status = S_ASSIGNED
    notes.notify(session, staff_id, f"Complaint {c.complaint_code} has been assigned to you.", c.id)
    if current:
        notes.notify(session, current.staff_id, f"Complaint {c.complaint_code} was reassigned to another staff member.", c.id)
    notes.notify(session, c.user_id, f"Complaint {c.complaint_code} has been assigned to a staff member.", c.id)


def assign_department(session: Session, actor: SessionUser, complaint_id: int, department_id: int) -> None:
    require_role(actor, ROLE_ADMIN)
    c = get_complaint(session, complaint_id, lock=True)
    dept = session.get(Department, department_id)
    if dept is None:
        raise NotFoundError("Department not found.")
    if c.department_id == department_id:
        return
    old = session.get(Department, c.department_id).name if c.department_id else "none"
    c.department_id = department_id
    record_history(session, c, c.status, c.status, actor.id, f"Department changed: {old} -> {dept.name}.", internal=True)


def set_priority(session: Session, actor: SessionUser, complaint_id: int, priority: str) -> None:
    require_role(actor, ROLE_ADMIN)
    if priority not in PRIORITIES:
        raise ValidationFailure("Invalid priority.")
    c = get_complaint(session, complaint_id, lock=True)
    if c.priority == priority:
        return
    old = c.priority
    c.priority = priority
    c.due_at = c.created_at + timedelta(hours=SLA_HOURS[priority])  # SLA follows priority
    record_history(session, c, c.status, c.status, actor.id, f"Priority changed: {old} -> {priority}.")
    notes.notify(session, c.user_id, f"Priority of {c.complaint_code} changed to {priority}.", c.id)
