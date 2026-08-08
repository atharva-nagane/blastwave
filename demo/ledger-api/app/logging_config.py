import json
import logging


class JsonFormatter(logging.Formatter):
    extra_fields = ("request_id", "latency_ms", "error_kind", "path")

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "msg": record.getMessage(),
        }
        for field in self.extra_fields:
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        return json.dumps(payload)


def configure(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger
