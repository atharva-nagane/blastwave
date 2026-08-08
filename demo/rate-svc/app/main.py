import asyncio
import json
import logging
import os
import random

from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator

BASE_LATENCY_MS = int(os.getenv("RATE_SVC_BASE_LATENCY_MS", "50"))

RATES = {
    "USD-EUR": 0.92,
    "USD-GBP": 0.79,
    "USD-JPY": 155.3,
    "EUR-USD": 1.09,
    "GBP-USD": 1.27,
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(
            {
                "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
                "level": record.levelname,
                "msg": record.getMessage(),
            }
        )


logger = logging.getLogger("rate-svc")
handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
logger.handlers = [handler]
logger.setLevel(logging.INFO)
logger.propagate = False

app = FastAPI(title="rate-svc")
Instrumentator().instrument(app).expose(app)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/rate/{pair}")
async def get_rate(pair: str):
    await asyncio.sleep(BASE_LATENCY_MS / 1000)
    rate = RATES.get(pair, round(random.uniform(0.5, 1.5), 4))
    logger.info(f"served rate for {pair}")
    return {"pair": pair, "rate": rate}
