"""Application settings loaded from environment variables / the .env file.

Nothing sensitive is hardcoded. On Streamlit Community Cloud, top-level secrets
are exposed as environment variables, so the same names work there.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class ConfigError(RuntimeError):
    """The environment configuration is missing or invalid."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    # Database
    db_server: str
    db_name: str = "SmartComplaintDB"
    db_username: str | None = None
    db_password: SecretStr | None = None
    db_driver: str = "ODBC Driver 18 for SQL Server"
    db_trusted_connection: bool = False
    db_encrypt: bool = False
    db_trust_server_certificate: bool = True
    db_connect_timeout: int = 15

    # Application
    app_timezone: str = "Asia/Kolkata"
    max_upload_mb: int = 5
    max_attachments: int = 3

    # Bootstrap administrator
    admin_full_name: str = "System Administrator"
    admin_email: str | None = None
    admin_phone: str = "9999999999"
    admin_password: SecretStr | None = None

    @field_validator("db_name")
    @classmethod
    def _safe_db_name(cls, value: str) -> str:
        # The name is placed inside CREATE DATABASE [..], which cannot be parameterised.
        if not re.fullmatch(r"[A-Za-z0-9_]{1,100}", value):
            raise ValueError("DB_NAME may contain only letters, digits and underscores")
        return value

    @model_validator(mode="after")
    def _check_credentials(self) -> "Settings":
        if not self.db_trusted_connection and not (self.db_username and self.db_password):
            raise ValueError(
                "DB_USERNAME and DB_PASSWORD are required when DB_TRUSTED_CONNECTION=no"
            )
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as exc:
        # Report names + messages only, never the offending values (may be secrets).
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']).upper() or 'CONFIG'}: {e['msg']}"
            for e in exc.errors()
        )
        raise ConfigError(f"Invalid configuration in .env / environment: {problems}") from None
