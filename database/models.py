"""SQLAlchemy ORM models for the Smart Complaint Management System."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, LargeBinary,
    String, Unicode, UnicodeText, text,
)
from sqlalchemy.dialects import mssql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from config.constants import CATEGORIES, PRIORITIES, ROLES, STATUSES


def utcnow() -> datetime:
    """Naive UTC timestamp (stored as DATETIME in SQL Server)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _in(column: str, values: list[str]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


# Explicit SQL Server types (avoid deprecated NTEXT / IMAGE).
LongText = UnicodeText().with_variant(mssql.NVARCHAR("max"), "mssql")
LongBinary = LargeBinary().with_variant(mssql.VARBINARY("max"), "mssql")


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class Department(TimestampMixin, Base):
    __tablename__ = "Departments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(Unicode(100), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Unicode(300))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class User(TimestampMixin, Base):
    __tablename__ = "Users"
    __table_args__ = (
        CheckConstraint(_in("role", ROLES), name="ck_users_role"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    full_name: Mapped[str] = mapped_column(Unicode(100), nullable=False)
    email: Mapped[str] = mapped_column(Unicode(255), nullable=False, unique=True)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(100), nullable=False)
    address: Mapped[str] = mapped_column(Unicode(300), nullable=False)
    role: Mapped[str] = mapped_column(String(10), nullable=False, default="User", index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("Departments.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)

    department: Mapped["Department | None"] = relationship()


class Complaint(TimestampMixin, Base):
    __tablename__ = "Complaints"
    __table_args__ = (
        CheckConstraint(_in("status", STATUSES), name="ck_complaints_status"),
        CheckConstraint(_in("priority", PRIORITIES), name="ck_complaints_priority"),
        CheckConstraint(_in("category", CATEGORIES), name="ck_complaints_category"),
        Index("ix_complaints_status_priority", "status", "priority"),
        Index("ix_complaints_user_created", "user_id", "created_at"),
        Index("ix_complaints_department", "department_id"),
        Index("ix_complaints_category", "category"),
        Index("ix_complaints_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_code: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("Users.id"), nullable=False)
    title: Mapped[str] = mapped_column(Unicode(200), nullable=False)
    description: Mapped[str] = mapped_column(LongText, nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("Departments.id"))
    priority: Mapped[str] = mapped_column(String(10), nullable=False, default="Medium")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="Submitted")
    location: Mapped[str] = mapped_column(Unicode(200), nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(DateTime)          # SLA deadline
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    reopen_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rejection_reason: Mapped[str | None] = mapped_column(LongText)
    possible_duplicate_of_id: Mapped[int | None] = mapped_column(ForeignKey("Complaints.id"))

    user: Mapped["User"] = relationship(foreign_keys=[user_id])
    department: Mapped["Department | None"] = relationship()


class ComplaintAssignment(TimestampMixin, Base):
    __tablename__ = "ComplaintAssignments"
    __table_args__ = (
        Index("ix_assignments_staff_active", "staff_id", "is_active"),
        Index("ix_assignments_complaint", "complaint_id"),
        # Integrity: at most ONE active assignment per complaint.
        Index(
            "ux_assignments_one_active", "complaint_id", unique=True,
            mssql_where=text("is_active = 1"), sqlite_where=text("is_active = 1"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("Complaints.id"), nullable=False)
    staff_id: Mapped[int] = mapped_column(ForeignKey("Users.id"), nullable=False)
    assigned_by: Mapped[int] = mapped_column(ForeignKey("Users.id"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    remarks: Mapped[str | None] = mapped_column(Unicode(500))


class ComplaintHistory(TimestampMixin, Base):
    __tablename__ = "ComplaintHistory"
    __table_args__ = (Index("ix_history_complaint_created", "complaint_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("Complaints.id"), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(20))
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    updated_by: Mapped[int] = mapped_column(ForeignKey("Users.id"), nullable=False)
    remarks: Mapped[str | None] = mapped_column(LongText)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class ComplaintAttachment(TimestampMixin, Base):
    """Attachments are stored in the database so they survive redeployments."""
    __tablename__ = "ComplaintAttachments"
    __table_args__ = (Index("ix_attachments_complaint", "complaint_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("Complaints.id"), nullable=False)
    original_filename: Mapped[str] = mapped_column(Unicode(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    file_data: Mapped[bytes] = mapped_column(LongBinary, nullable=False, deferred=True)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("Users.id"), nullable=False)


class Notification(TimestampMixin, Base):
    __tablename__ = "Notifications"
    __table_args__ = (Index("ix_notifications_user_read", "user_id", "is_read"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("Users.id"), nullable=False)
    complaint_id: Mapped[int | None] = mapped_column(ForeignKey("Complaints.id"))
    message: Mapped[str] = mapped_column(Unicode(500), nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
