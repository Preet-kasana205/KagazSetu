"""Structured JSON logging with automatic PII redaction for Cloud Logging."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone

from app.security import redact_pii_text


class RedactingJsonFormatter(logging.Formatter):
    """Formats logs as Cloud Logging-compatible JSON while redacting sensitive numbers."""

    def format(self, record: logging.LogRecord) -> str:
        message = redact_pii_text(record.getMessage())
        payload: dict[str, object] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": message,
        }
        if hasattr(record, "extra_fields") and isinstance(record.extra_fields, dict):
            safe_extra = {}
            for key, val in record.extra_fields.items():
                safe_extra[key] = redact_pii_text(str(val)) if isinstance(val, str) else val
            payload["context"] = safe_extra
        if record.exc_info:
            payload["exception"] = redact_pii_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure root logger with PII-redacting JSON output."""
    root = logging.getLogger()
    root.setLevel(level)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(RedactingJsonFormatter())
    root.handlers = [handler]
    return logging.getLogger("kagazsetu")
