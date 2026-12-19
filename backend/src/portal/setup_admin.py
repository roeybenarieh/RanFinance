"""Provision the single admin, or reset its password, from a local terminal."""

import argparse
import getpass
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from portal.auth.service import (
    AdminAlreadyExists,
    provision_admin,
    reset_admin_password,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Provision the portal administrator")
    parser.add_argument("--email", help="Admin login and notification email")
    parser.add_argument(
        "--reset-password",
        action="store_true",
        help="Set a new password for the existing admin instead of creating one",
    )
    args = parser.parse_args()
    if not args.reset_password and not args.email:
        parser.error("--email is required when creating the admin.")

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        parser.error("DATABASE_URL must be set.")

    password = getpass.getpass("Admin password: ")
    confirmation = getpass.getpass("Confirm password: ")
    if password != confirmation:
        parser.error("Passwords do not match.")

    engine = create_engine(database_url, hide_parameters=True)
    factory = sessionmaker(bind=engine)
    try:
        if args.reset_password:
            reset_admin_password(factory, password)
        else:
            provision_admin(factory, args.email, password)
    except (AdminAlreadyExists, ValueError) as exc:
        parser.error(str(exc))
    finally:
        engine.dispose()
    print("Admin password reset." if args.reset_password else "Admin account created.")


if __name__ == "__main__":
    main()
