"""Pydantic input models and validation helpers."""
from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, EmailStr, field_validator, model_validator

from config.constants import CATEGORIES, PRIORITIES, ROLES


def validate_password_strength(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(password.encode("utf-8")) > 72:
        raise ValueError("Password must be at most 72 bytes long.")
    if not re.search(r"[a-z]", password):
        raise ValueError("Password needs at least one lowercase letter.")
    if not re.search(r"[A-Z]", password):
        raise ValueError("Password needs at least one uppercase letter.")
    if not re.search(r"\d", password):
        raise ValueError("Password needs at least one digit.")
    return password


class _Base(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class RegisterInput(_Base):
    full_name: str
    email: EmailStr
    phone: str
    password: str
    confirm_password: str | None = None
    address: str

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not 2 <= len(v) <= 100:
            raise ValueError("Full name must be 2-100 characters.")
        if re.search(r"[<>]", v):
            raise ValueError("Full name contains invalid characters.")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return v.lower()

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        if not re.fullmatch(r"\+?[0-9][0-9 \-]{6,17}[0-9]", v):
            raise ValueError("Enter a valid phone number (7-15 digits, optional +).")
        return v

    @field_validator("password")
    @classmethod
    def _password(cls, v: str) -> str:
        return validate_password_strength(v)

    @field_validator("address")
    @classmethod
    def _address(cls, v: str) -> str:
        if not 5 <= len(v) <= 300:
            raise ValueError("Address must be 5-300 characters.")
        return v

    @model_validator(mode="after")
    def _match(self) -> "RegisterInput":
        if self.confirm_password is not None and self.confirm_password != self.password:
            raise ValueError("Passwords do not match.")
        return self


class AdminCreateUserInput(RegisterInput):
    role: str
    department_id: int | None = None

    @field_validator("role")
    @classmethod
    def _role(cls, v: str) -> str:
        if v not in ROLES:
            raise ValueError("Invalid role.")
        return v


class ComplaintInput(_Base):
    title: str
    description: str
    category: str
    department_id: int | None = None
    priority: str = "Medium"
    location: str

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        if not 5 <= len(v) <= 200:
            raise ValueError("Title must be 5-200 characters.")
        return v

    @field_validator("description")
    @classmethod
    def _desc(cls, v: str) -> str:
        if not 20 <= len(v) <= 4000:
            raise ValueError("Description must be 20-4000 characters.")
        return v

    @field_validator("category")
    @classmethod
    def _cat(cls, v: str) -> str:
        if v not in CATEGORIES:
            raise ValueError("Invalid category.")
        return v

    @field_validator("priority")
    @classmethod
    def _prio(cls, v: str) -> str:
        if v not in PRIORITIES:
            raise ValueError("Invalid priority.")
        return v

    @field_validator("location")
    @classmethod
    def _loc(cls, v: str) -> str:
        if not 3 <= len(v) <= 200:
            raise ValueError("Location must be 3-200 characters.")
        return v


def format_validation_errors(exc) -> list[str]:
    """Pydantic ValidationError -> short human messages."""
    out = []
    for err in exc.errors():
        field = ".".join(str(p) for p in err["loc"]).replace("_", " ").capitalize()
        msg = err["msg"].removeprefix("Value error, ")
        out.append(f"{field}: {msg}" if field else msg)
    return out
