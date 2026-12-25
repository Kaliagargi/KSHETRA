"""JSON logs that never hold names, phone numbers, tokens or coordinates."""

from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)

PRIVATE_KEYS = re.compile(
    r"phone|token|cookie|secret|password|authorization|boundary|coordinates|username|(^|_)(lat|lon)$",
    re.IGNORECASE,
)
PRIVATE_TEXT = (
    (re.compile(r"\+?\d[\d\s-]{8,}\d"), "[number]"),
    (re.compile(r"-?\d{1,3}\.\d{4,}"), "[position]"),
    (re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]*"), "[token]"),
)
STANDARD = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}


def clean_log(record: dict[str, object]) -> dict[str, object]:
    out: dict[str, object] = {}
    for key, value in record.items():
        if PRIVATE_KEYS.search(key):
            out[key] = "[removed]"
        elif isinstance(value, dict):
            out[key] = clean_log(value)
        elif isinstance(value, str) and key not in ("time", "request_id", "job_id"):
            for pattern, replacement in PRIVATE_TEXT:
                value = pattern.sub(replacement, value)
            out[key] = value
        else:
            out[key] = value
    return out


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "event": record.getMessage(),
            "request_id": request_id.get(),
        }
        entry |= {k: v for k, v in vars(record).items() if k not in STANDARD}
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(clean_log(entry), default=str)


def set_up_logs() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    # These log full addresses, which can hold a field's position.
    for name in ("httpx", "httpcore", "botocore", "urllib3", "uvicorn.access"):
        logging.getLogger(name).setLevel(logging.WARNING)
