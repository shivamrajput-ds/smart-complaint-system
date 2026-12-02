"""SQL Server connectivity (SQLAlchemy + pyodbc) built with URL.create()."""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from config.settings import get_settings

log = logging.getLogger(__name__)

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _odbc_escape(value: str) -> str:
    """Brace-quote a value for an ODBC connection string."""
    return "{" + value.replace("}", "}}") + "}"


def build_odbc_string(database: str) -> str:
    s = get_settings()
    parts = [
        f"Driver={{{s.db_driver}}}",
        f"Server={s.db_server}",
        f"Database={database}",
        f"Encrypt={'yes' if s.db_encrypt else 'no'}",
        f"TrustServerCertificate={'yes' if s.db_trust_server_certificate else 'no'}",
        f"Connection Timeout={s.db_connect_timeout}",
    ]
    if s.db_trusted_connection:
        parts.append("Trusted_Connection=yes")  # Windows Authentication
    else:
        parts.append(f"UID={_odbc_escape(s.db_username or '')}")
        parts.append(f"PWD={_odbc_escape(s.db_password.get_secret_value() if s.db_password else '')}")
    return ";".join(parts)


def build_url(database: str | None = None) -> URL:
    """SQLAlchemy URL. The ODBC string (which may hold a password) is never logged."""
    s = get_settings()
    return URL.create(
        "mssql+pyodbc",
        query={"odbc_connect": build_odbc_string(database or s.db_name)},
    )


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = create_engine(build_url(), pool_pre_ping=True, pool_recycle=1800)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(bind=get_engine(), expire_on_commit=False, autoflush=True)
    return _session_factory


@contextmanager
def session_scope() -> Iterator[Session]:
    """One transaction per block: commit on success, roll back on any error."""
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def reset_engine() -> None:
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def create_database_if_missing() -> bool:
    """Create the target database if absent. Returns True when it was created.

    CREATE DATABASE cannot run inside a transaction, so we connect to `master`
    in AUTOCOMMIT mode. Requires the `dbcreator` (or sysadmin) server role.
    """
    s = get_settings()
    master = create_engine(
        build_url("master"), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    try:
        with master.connect() as conn:
            exists = conn.execute(text("SELECT DB_ID(:n)"), {"n": s.db_name}).scalar()
            if exists is None:
                conn.execute(text(f"CREATE DATABASE [{s.db_name}]"))
                log.info("Database %s created", s.db_name)
                return True
            return False
    finally:
        master.dispose()


# ---------------------------------------------------------------- diagnostics
def scrub(message: str) -> str:
    """Remove secrets from an error message before it is shown or logged."""
    s = get_settings()
    if s.db_password:
        secret = s.db_password.get_secret_value()
        if secret:
            message = message.replace(secret, "***")
    return message


def error_text(exc: BaseException) -> str:
    """The real driver/SQL Server error, with secrets removed."""
    return scrub(str(getattr(exc, "orig", None) or exc))


def diagnose_error(exc: BaseException) -> list[str]:
    """Plain-language fixes for the most common SQL Server connection failures."""
    msg = f"{exc} {getattr(exc, 'orig', '')}".lower()
    hints: list[str] = []

    if "im002" in msg or "data source name not found" in msg or "can't open lib" in msg:
        hints.append(
            "ODBC driver not found. Install 'Microsoft ODBC Driver 18 for SQL Server' "
            "(or set DB_DRIVER in .env to a driver you have, e.g. 'ODBC Driver 17 for SQL Server'). "
            "Installed drivers: Start > 'ODBC Data Sources (64-bit)' > Drivers tab."
        )
    if "libodbc" in msg or "unixodbc" in msg:
        hints.append("unixODBC is missing (Linux/macOS only): install 'unixodbc' and the Microsoft ODBC driver for your OS.")
    if any(k in msg for k in ("08001", "named pipes", "could not open a connection",
                              "server was not found", "error: 40", "[53]", "[2]", "timeout expired", "hyt00")):
        hints += [
            "SQL Server could not be reached. Check DB_SERVER in .env (format HOST\\INSTANCE, "
            "e.g. SHIVAM_RAJPUT\\SQLEXPRESS; use a single backslash).",
            "Open 'SQL Server Configuration Manager' > SQL Server Services and make sure "
            "'SQL Server (SQLEXPRESS)' is Running.",
            "Named instances need the 'SQL Server Browser' service running. Alternatively enable "
            "TCP/IP (SQL Server Network Configuration > Protocols for SQLEXPRESS), restart the "
            "service, and set DB_SERVER=localhost,<port>.",
        ]
    if "certificate" in msg or "ssl" in msg or "tls" in msg:
        hints.append("TLS/certificate error: set DB_TRUST_SERVER_CERTIFICATE=yes and DB_ENCRYPT=no in .env.")
    if "login failed" in msg or "18456" in msg or "28000" in msg:
        hints += [
            "Login failed. With Windows Authentication the account that runs Streamlit must exist as "
            "a SQL Server login: SSMS > Security > Logins > New Login > add your Windows user.",
            "To let the app create the database, give that login the 'dbcreator' server role "
            "(or create SmartComplaintDB yourself in SSMS and make the login 'db_owner' on it).",
            "Windows Authentication only works when Streamlit runs on a Windows machine as that user; "
            "it cannot work from Streamlit Community Cloud. Use a SQL login there (DB_TRUSTED_CONNECTION=no).",
        ]
    if "4060" in msg or "cannot open database" in msg:
        hints.append("Database not accessible: create it in SSMS or grant your login access to it.")
    if "permission denied" in msg and "create database" in msg:
        hints.append("Your login cannot create databases: add the 'dbcreator' role, or create the database manually in SSMS.")
    if not hints:
        hints.append("Check .env values and that SQL Server is running. The error above is exactly what SQL Server/ODBC returned.")
    return hints


def check_connection() -> tuple[bool, str]:
    """Quick health probe: returns (ok, server version or error text)."""
    try:
        with get_engine().connect() as conn:
            version = conn.execute(text("SELECT @@VERSION")).scalar() or ""
        return True, str(version).splitlines()[0]
    except Exception as exc:  # noqa: BLE001 - surfaced to the UI
        return False, error_text(exc)
