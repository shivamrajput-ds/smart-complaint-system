"""Create an additional administrator from the command line.

    uv run python -m database.create_admin
"""
from getpass import getpass

from pydantic import ValidationError

from config.constants import ROLE_ADMIN
from database.connection import session_scope
from database.init_db import initialize_database
from database.models import User
from utils.security import hash_password
from utils.validators import RegisterInput, format_validation_errors


def main() -> None:
    initialize_database()
    try:
        data = RegisterInput(full_name=input("Full name: "), email=input("Email: "), phone=input("Phone: "),
                             address=input("Address: "), password=getpass("Password: "))
    except ValidationError as exc:
        raise SystemExit("\n".join(format_validation_errors(exc)))
    with session_scope() as s:
        s.add(User(full_name=data.full_name, email=data.email, phone=data.phone, address=data.address,
                   role=ROLE_ADMIN, password_hash=hash_password(data.password)))
    print(f"Administrator {data.email} created.")


if __name__ == "__main__":
    main()
