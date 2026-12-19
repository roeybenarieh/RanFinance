"""Run the durable SMTP outbox worker."""

import os
import time
from urllib.parse import urlsplit

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from portal.logging_config import configure_logging
from portal.notifications.delivery import SmtpSender, deliver_one


def main() -> None:
    configure_logging()
    required = ("DATABASE_URL", "PORTAL_ORIGIN", "SMTP_HOST", "SMTP_FROM")
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        raise SystemExit(f"Missing configuration: {', '.join(missing)}")
    origin = os.environ["PORTAL_ORIGIN"].rstrip("/")
    parsed = urlsplit(origin)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.path
        or parsed.query
        or parsed.fragment
    ):
        raise SystemExit("PORTAL_ORIGIN must be an HTTPS origin without a path.")
    username = os.environ.get("SMTP_USERNAME", "")
    password = os.environ.get("SMTP_PASSWORD", "")
    if bool(username) != bool(password):
        raise SystemExit("Configure both SMTP_USERNAME and SMTP_PASSWORD, or neither.")
    sender = SmtpSender(
        os.environ["SMTP_HOST"],
        int(os.environ.get("SMTP_PORT", "587")),
        username,
        password,
    )
    engine = create_engine(
        os.environ["DATABASE_URL"], pool_pre_ping=True, hide_parameters=True
    )
    factory = sessionmaker(bind=engine)
    try:
        while True:
            if not deliver_one(factory, sender, origin, os.environ["SMTP_FROM"]):
                time.sleep(2)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
