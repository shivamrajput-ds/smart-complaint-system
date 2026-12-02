"""Create the database, tables and baseline data.

Run manually:   uv run python -m database.init_db
The Streamlit app also calls initialize_database() once on startup.
"""
from __future__ import annotations

import logging

from sqlalchemy import select

from config.constants import DEFAULT_DEPARTMENTS, ROLE_ADMIN
from config.settings import get_settings
from database.connection import create_database_if_missing, get_engine, session_scope
from database.models import Base, Department, User
from utils.security import hash_password
from utils.validators import validate_password_strength

log = logging.getLogger(__name__)


def seed_departments(session) -> int:
    existing = set(session.scalars(select(Department.name)))
    added = 0
    for name, description in DEFAULT_DEPARTMENTS:
        if name not in existing:
            session.add(Department(name=name, description=description))
            added += 1
    return added


def bootstrap_admin(session) -> str:
    """Create the first admin from .env if no admin exists. Returns a status message."""
    if session.scalar(select(User.id).where(User.role == ROLE_ADMIN).limit(1)) is not None:
        return "An administrator already exists."
    s = get_settings()
    if not (s.admin_email and s.admin_password):
        return "No admin exists and ADMIN_EMAIL / ADMIN_PASSWORD are not set in .env."
    try:
        validate_password_strength(s.admin_password.get_secret_value())
    except ValueError as exc:
        return f"Admin not created: ADMIN_PASSWORD is too weak ({exc})"
    session.add(User(
        full_name=s.admin_full_name, email=s.admin_email.lower().strip(), phone=s.admin_phone,
        address="Head Office", role=ROLE_ADMIN,
        password_hash=hash_password(s.admin_password.get_secret_value()),
    ))
    return f"Default administrator created: {s.admin_email}"


def initialize_database() -> dict:
    """Idempotent: safe to run on every start."""
    created = create_database_if_missing()
    Base.metadata.create_all(get_engine())
    with session_scope() as session:
        departments_added = seed_departments(session)
        admin_status = bootstrap_admin(session)
    return {"database_created": created, "departments_added": departments_added, "admin": admin_status}


if __name__ == "__main__":
    from database.connection import diagnose_error, error_text

    logging.basicConfig(level=logging.INFO)
    try:
        result = initialize_database()
    except Exception as exc:  # noqa: BLE001
        print("\nFAILED:", error_text(exc))
        for hint in diagnose_error(exc):
            print(" -", hint)
        raise SystemExit(1)
    print("Database ready:", result)
