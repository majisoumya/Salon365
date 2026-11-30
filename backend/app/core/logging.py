"""Structured Logging with PII Masking."""

import json
import logging
import re
import sys
from datetime import datetime, timezone
from typing import Any, Dict


PHONE_PATTERN = re.compile(r"(\+?\d{1,3}[-.\s]?)?(\d{2,4})[-.\s]?(\d{3,4})[-.\s]?(\d{4})")
EMAIL_PATTERN = re.compile(r"([a-zA-Z0-9_.+-]+)@([a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)")


def mask_pii(text: str) -> str:
    """Masks phone numbers and emails in log messages."""
    if not isinstance(text, str):
        return text
    # Mask email (keep first letter and domain)
    masked = EMAIL_PATTERN.sub(lambda m: f"{m.group(1)[0]}***@{m.group(2)}", text)
    # Mask phone (keep last 4 digits)
    masked = PHONE_PATTERN.sub(lambda m: f"***-***-{m.group(4)}", masked)
    return masked


class JSONFormatter(logging.Formatter):
    """Custom JSON formatter with standard cloud observability fields."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": mask_pii(record.getMessage()),
        }

        # Include request_id and extra context if present
        if hasattr(record, "request_id"):
            log_entry["request_id"] = getattr(record, "request_id")
        if hasattr(record, "extra_context"):
            log_entry["context"] = getattr(record, "extra_context")

        if record.exc_info:
            log_entry["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_entry)


def setup_logging(log_level: str = "INFO", log_format: str = "json") -> None:
    """Configures application-wide logging."""
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))

    # Clear existing handlers
    root_logger.handlers.clear()

    handler = logging.StreamHandler(sys.stdout)
    if log_format.lower() == "json":
        handler.setFormatter(JSONFormatter())
    else:
        handler.setFormatter(
            logging.Formatter("[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s")
        )

    root_logger.addHandler(handler)
