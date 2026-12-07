"""Logging configuration. Application code must never log document text, extracted
content, passwords or tokens; log identifiers and counts instead."""

from __future__ import annotations

import json
import logging
import sys

from .config import get_settings


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in ("request_id", "path", "status", "duration_ms"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exc_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    root = logging.getLogger()
    if getattr(root, "_ag_configured", False):
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    root.handlers[:] = [handler]
    root.setLevel(get_settings().log_level)
    # third-party parsers can log fragments of document content at DEBUG level
    for noisy in ("pdfminer", "PIL", "docx"):
        logging.getLogger(noisy).setLevel(logging.ERROR)
    root._ag_configured = True  # type: ignore[attr-defined]
