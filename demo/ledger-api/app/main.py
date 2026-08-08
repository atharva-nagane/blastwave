import asyncio
import os
import time
import uuid
from contextlib import asynccontextmanager

import asyncpg
import httpx
import redis.asyncio as redis
from fastapi import FastAPI, HTTPException, Request
from prometheus_fastapi_instrumentator import Instrumentator

from app.logging_config import configure

SLOW_PATH = os.getenv("LEDGER_SLOW_PATH", "false").lower() == "true"
RATE_SVC_URL = os.getenv("RATE_SVC_URL", "http://rate-svc:8000")
DB_DSN = os.getenv("DATABASE_URL", "postgresql://ledger:ledger@ledger-db:5432/ledger")
REDIS_URL = os.getenv("REDIS_URL", "redis://ledger-cache:6379/0")
DB_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "10"))
RATE_CACHE_TTL_SECONDS = int(os.getenv("RATE_CACHE_TTL_SECONDS", "30"))
RATE_SVC_TIMEOUT_SECONDS = float(os.getenv("RATE_SVC_TIMEOUT_SECONDS", "2.0"))
SLOW_PATH_DELAY_SECONDS = float(os.getenv("LEDGER_SLOW_PATH_DELAY_SECONDS", "1.5"))

logger = configure("ledger")
state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    state["db"] = await asyncpg.create_pool(DB_DSN, min_size=1, max_size=DB_POOL_SIZE)
    state["redis"] = redis.from_url(REDIS_URL, decode_responses=True)
    state["http"] = httpx.AsyncClient(timeout=RATE_SVC_TIMEOUT_SECONDS)
    yield
    await state["db"].close()
    await state["redis"].aclose()
    await state["http"].aclose()


app = FastAPI(title="ledger", lifespan=lifespan)
Instrumentator().instrument(app).expose(app)


@app.middleware("http")
async def request_logging(request: Request, call_next):
    request_id = str(uuid.uuid4())
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:
        latency_ms = (time.perf_counter() - start) * 1000
        logger.error(
            "unhandled error",
            extra={
                "request_id": request_id,
                "latency_ms": round(latency_ms, 2),
                "error_kind": type(exc).__name__,
                "path": request.url.path,
            },
        )
        raise
    latency_ms = (time.perf_counter() - start) * 1000
    logger.info(
        "request completed",
        extra={"request_id": request_id, "latency_ms": round(latency_ms, 2), "path": request.url.path},
    )
    response.headers["x-request-id"] = request_id
    return response


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/balance/{account_id}")
async def get_balance(account_id: int):
    cache_key = f"balance:{account_id}"
    cached = await state["redis"].get(cache_key)
    if cached is not None:
        return {"account_id": account_id, "balance": float(cached), "cached": True}

    async with state["db"].acquire() as conn:
        row = await conn.fetchrow("select balance from accounts where id = $1", account_id)
    if row is None:
        raise HTTPException(status_code=404, detail="account not found")

    await state["redis"].set(cache_key, str(row["balance"]), ex=5)
    return {"account_id": account_id, "balance": float(row["balance"]), "cached": False}


@app.get("/rate/{pair}")
async def get_rate(pair: str):
    cache_key = f"rate:{pair}"
    cached = await state["redis"].get(cache_key)
    if cached is not None:
        return {"pair": pair, "rate": float(cached), "cached": True}

    try:
        resp = await state["http"].get(f"{RATE_SVC_URL}/rate/{pair}")
        resp.raise_for_status()
    except httpx.TimeoutException:
        logger.error("rate-svc call timed out", extra={"error_kind": "downstream_timeout", "path": f"/rate/{pair}"})
        raise HTTPException(status_code=504, detail="rate service timed out")
    except httpx.HTTPError:
        logger.error("rate-svc call failed", extra={"error_kind": "downstream_error", "path": f"/rate/{pair}"})
        raise HTTPException(status_code=502, detail="rate service unavailable")

    rate = resp.json()["rate"]
    await state["redis"].set(cache_key, str(rate), ex=RATE_CACHE_TTL_SECONDS)
    return {"pair": pair, "rate": rate, "cached": False}


@app.post("/transfer")
async def transfer(payload: dict):
    from_id = payload["from_account"]
    to_id = payload["to_account"]
    amount = payload["amount"]

    if SLOW_PATH:
        await asyncio.sleep(SLOW_PATH_DELAY_SECONDS)

    async with state["db"].acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "select balance from accounts where id = $1 for update", from_id
            )
            if row is None or row["balance"] < amount:
                raise HTTPException(status_code=400, detail="insufficient funds")
            await conn.execute("update accounts set balance = balance - $1 where id = $2", amount, from_id)
            await conn.execute("update accounts set balance = balance + $1 where id = $2", amount, to_id)

    await state["redis"].delete(f"balance:{from_id}", f"balance:{to_id}")
    return {"status": "ok", "from_account": from_id, "to_account": to_id, "amount": amount}
