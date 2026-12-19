"""One JSON event per log line, shared by the API and the email worker."""

import json
import logging
import sys


def configure_logging() -> None:
    logger = logging.getLogger("portal")
    if logger.handlers:
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def log_event(event: str, **fields: object) -> None:
    """Log a stable event name with allow-listed fields. Never pass secrets or PII."""
    logging.getLogger("portal").info(
        json.dumps({"event": event, **fields}, default=str)
    )
