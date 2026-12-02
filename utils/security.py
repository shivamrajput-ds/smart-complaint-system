"""Password hashing and file-upload validation."""
from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from pathlib import PurePath

import bcrypt

from config.settings import get_settings

# --- passwords --------------------------------------------------------------
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("ascii"))
    except (ValueError, TypeError):
        return False


# Used to keep login timing similar when the e-mail does not exist.
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


# --- uploads ----------------------------------------------------------------
class UploadError(ValueError):
    pass


@dataclass(frozen=True)
class ValidatedFile:
    filename: str
    content_type: str
    data: bytes

    @property
    def size(self) -> int:
        return len(self.data)


# extension -> (content type, magic-byte prefixes)
_ALLOWED = {
    ".pdf": ("application/pdf", (b"%PDF-",)),
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
}
ALLOWED_EXTENSIONS = [e.lstrip(".") for e in _ALLOWED]


def sanitize_filename(name: str) -> str:
    base = PurePath(name.replace("\\", "/")).name
    base = re.sub(r"[^\w.\- ]", "_", base, flags=re.UNICODE).strip(" .")
    return (base or "attachment")[:150]


def validate_upload(filename: str, data: bytes) -> ValidatedFile:
    """Check extension, size and real file signature (not just the name)."""
    settings = get_settings()
    clean = sanitize_filename(filename)
    ext = PurePath(clean).suffix.lower()
    if ext not in _ALLOWED:
        raise UploadError(f"'{clean}': only {', '.join(ALLOWED_EXTENSIONS)} files are allowed.")
    if not data:
        raise UploadError(f"'{clean}' is empty.")
    if len(data) > settings.max_upload_bytes:
        raise UploadError(f"'{clean}' exceeds the {settings.max_upload_mb} MB limit.")
    content_type, magics = _ALLOWED[ext]
    if not any(data.startswith(m) for m in magics):
        raise UploadError(f"'{clean}' does not look like a valid {ext[1:].upper()} file.")
    return ValidatedFile(clean, content_type, data)
