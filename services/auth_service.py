"""Registration, login, role checks and user administration."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from config.constants import LOCKOUT_MINUTES, MAX_FAILED_LOGINS, ROLE_ADMIN, ROLE_STAFF, ROLE_USER, ROLES
from database.models import Department, User
from services.exceptions import AuthError, NotFoundError, PermissionDenied, ValidationFailure
from utils.helpers import utcnow
from utils.security import DUMMY_HASH, hash_password, verify_password
from utils.validators import AdminCreateUserInput, RegisterInput, validate_password_strength

GENERIC_LOGIN_ERROR = "Invalid email or password."


@dataclass(frozen=True)
class SessionUser:
    id: int
    full_name: str
    email: str
    role: str
    department_id: int | None = None


def _to_session_user(u: User) -> SessionUser:
    return SessionUser(u.id, u.full_name, u.email, u.role, u.department_id)


def require_role(actor: SessionUser | None, *roles: str) -> SessionUser:
    if actor is None or actor.role not in roles:
        raise PermissionDenied("You are not authorised to perform this action.")
    return actor


# ------------------------------------------------------------------ public
def register_user(session: Session, data: RegisterInput) -> SessionUser:
    """Public self-registration. ALWAYS creates a 'User' role account."""
    return _create_user(session, data, ROLE_USER, None)


def authenticate(session: Session, email: str, password: str) -> SessionUser:
    """Verify credentials. Failed-attempt bookkeeping is committed before raising."""
    now = utcnow()
    user = session.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        verify_password(password, DUMMY_HASH)  # keep timing similar
        raise AuthError(GENERIC_LOGIN_ERROR)
    if user.locked_until and user.locked_until > now:
        mins = int((user.locked_until - now).total_seconds() // 60) + 1
        raise AuthError(f"Too many failed attempts. Try again in about {mins} minute(s).")
    if not verify_password(password, user.password_hash):
        user.failed_login_count += 1
        if user.failed_login_count >= MAX_FAILED_LOGINS:
            user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
            user.failed_login_count = 0
        session.commit()
        raise AuthError(GENERIC_LOGIN_ERROR)
    if not user.is_active:
        raise AuthError("This account has been deactivated. Contact an administrator.")
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    session.flush()
    return _to_session_user(user)


def get_session_user(session: Session, user_id: int) -> SessionUser | None:
    """Re-validate a logged-in user (still exists, still active, current role)."""
    u = session.get(User, user_id)
    return _to_session_user(u) if u and u.is_active else None


# ------------------------------------------------------------------- admin
def _create_user(session: Session, data: RegisterInput, role: str, department_id: int | None) -> SessionUser:
    email = data.email.lower()
    if session.scalar(select(User.id).where(User.email == email)) is not None:
        raise ValidationFailure("An account with this email already exists.")
    user = User(
        full_name=data.full_name, email=email, phone=data.phone, address=data.address,
        password_hash=hash_password(data.password), role=role, department_id=department_id,
    )
    session.add(user)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise ValidationFailure("An account with this email already exists.") from None
    return _to_session_user(user)


def admin_create_user(session: Session, actor: SessionUser, data: AdminCreateUserInput) -> SessionUser:
    require_role(actor, ROLE_ADMIN)
    if data.department_id is not None and session.get(Department, data.department_id) is None:
        raise ValidationFailure("Selected department does not exist.")
    dept = data.department_id if data.role == ROLE_STAFF else None
    return _create_user(session, data, data.role, dept)


def list_users(session: Session, actor: SessionUser, role: str | None = None, search: str | None = None) -> list[dict]:
    require_role(actor, ROLE_ADMIN)
    q = select(User, Department.name.label("dept")).outerjoin(Department, Department.id == User.department_id)
    if role:
        q = q.where(User.role == role)
    if search:
        s = search.strip().lower()
        q = q.where(or_(func.lower(User.full_name).contains(s, autoescape=True),
                        func.lower(User.email).contains(s, autoescape=True)))
    q = q.order_by(User.created_at.desc())
    return [
        {"id": u.id, "full_name": u.full_name, "email": u.email, "phone": u.phone, "role": u.role,
         "department": dept, "department_id": u.department_id, "is_active": u.is_active,
         "created_at": u.created_at, "last_login_at": u.last_login_at}
        for u, dept in session.execute(q)
    ]


def update_user(session: Session, actor: SessionUser, user_id: int, *, role: str, is_active: bool,
                department_id: int | None) -> None:
    require_role(actor, ROLE_ADMIN)
    if role not in ROLES:
        raise ValidationFailure("Invalid role.")
    user = session.get(User, user_id)
    if user is None:
        raise NotFoundError("User not found.")
    if user.id == actor.id and (role != ROLE_ADMIN or not is_active):
        raise ValidationFailure("You cannot remove your own admin access or deactivate yourself.")
    if user.role == ROLE_ADMIN and (role != ROLE_ADMIN or not is_active):
        others = session.scalar(
            select(func.count(User.id)).where(User.role == ROLE_ADMIN, User.is_active == True, User.id != user.id)  # noqa: E712
        )
        if not others:
            raise ValidationFailure("At least one active administrator must remain.")
    user.role = role
    user.is_active = is_active
    user.department_id = department_id if role == ROLE_STAFF else None
    if is_active:
        user.locked_until, user.failed_login_count = None, 0


def reset_password(session: Session, actor: SessionUser, user_id: int, new_password: str) -> None:
    require_role(actor, ROLE_ADMIN)
    try:
        validate_password_strength(new_password)
    except ValueError as exc:
        raise ValidationFailure(str(exc)) from None
    user = session.get(User, user_id)
    if user is None:
        raise NotFoundError("User not found.")
    user.password_hash = hash_password(new_password)
    user.locked_until, user.failed_login_count = None, 0


def change_own_password(session: Session, actor: SessionUser, current: str, new: str) -> None:
    user = session.get(User, actor.id)
    if user is None or not verify_password(current, user.password_hash):
        raise AuthError("Current password is incorrect.")
    try:
        validate_password_strength(new)
    except ValueError as exc:
        raise ValidationFailure(str(exc)) from None
    user.password_hash = hash_password(new)


def list_departments(session: Session) -> list[dict]:
    rows = session.scalars(select(Department).where(Department.is_active == True).order_by(Department.name))  # noqa: E712
    return [{"id": d.id, "name": d.name} for d in rows]
