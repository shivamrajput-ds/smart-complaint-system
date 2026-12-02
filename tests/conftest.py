"""Test fixtures.

NOTE: tests use a throwaway in-memory SQLite database purely so the business logic can
be verified without a SQL Server instance. The application itself never falls back to SQLite.
"""
import os
os.environ.setdefault("DB_SERVER", "localhost")
os.environ.setdefault("DB_TRUSTED_CONNECTION", "yes")

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database.models import Base, Department
from config.constants import DEFAULT_DEPARTMENTS


@pytest.fixture()
def session():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    event.listen(engine, "connect", lambda c, _: c.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine, expire_on_commit=False)()
    for n, d in DEFAULT_DEPARTMENTS:
        s.add(Department(name=n, description=d))
    s.commit()
    yield s
    s.close()
