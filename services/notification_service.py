"""In-app notifications (no e-mail/SMS is sent)."""
from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from config.constants import ROLE_ADMIN
from database.models import Notification, User


def notify(session: Session, user_id: int, message: str, complaint_id: int | None = None) -> None:
    session.add(Notification(user_id=user_id, complaint_id=complaint_id, message=message[:500]))


def notify_admins(session: Session, message: str, complaint_id: int | None = None, exclude: int | None = None) -> None:
    ids = session.scalars(select(User.id).where(User.role == ROLE_ADMIN, User.is_active == True))  # noqa: E712
    for uid in ids:
        if uid != exclude:
            notify(session, uid, message, complaint_id)


def unread_count(session: Session, user_id: int) -> int:
    return session.scalar(
        select(func.count(Notification.id)).where(Notification.user_id == user_id, Notification.is_read == False)  # noqa: E712
    ) or 0


def list_notifications(session: Session, user_id: int, unread_only: bool = False, limit: int = 100) -> list[dict]:
    q = select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        q = q.where(Notification.is_read == False)  # noqa: E712
    q = q.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit)
    return [
        {"id": n.id, "message": n.message, "is_read": n.is_read, "created_at": n.created_at, "complaint_id": n.complaint_id}
        for n in session.scalars(q)
    ]


def mark_all_read(session: Session, user_id: int) -> None:
    session.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.is_read == False)  # noqa: E712
        .values(is_read=True)
    )
