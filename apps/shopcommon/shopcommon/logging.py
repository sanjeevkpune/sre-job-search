"""Structured (JSON) logging.

One JSON object per line is easy for machines (Loki, CloudWatch Logs Insights)
and still readable for humans with `jq`.
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime

_RESERVED = set(vars(logging.LogRecord("", 0, "", 0, "", (), None)).keys()) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "service": self.service,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        # Correlation: the same trace_id appears in Tempo, so logs <-> traces link up.
        try:
            from .tracing import current_ids

            trace_id, span_id = current_ids()
            if trace_id:
                payload["trace_id"], payload["span_id"] = trace_id, span_id
        except ImportError:  # tracing deps not installed
            pass
        # Anything passed with logger.info("...", extra={...}) becomes a field.
        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def setup_logging(service: str, level: str = "INFO") -> logging.Logger:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    # uvicorn's access log duplicates our request log; keep its errors only.
    logging.getLogger("uvicorn.access").disabled = True
    return logging.getLogger(service)
