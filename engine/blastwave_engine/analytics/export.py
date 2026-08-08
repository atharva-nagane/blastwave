from __future__ import annotations

import csv
import io
from typing import Optional

from blastwave_engine.analytics import Dataset
from blastwave_engine.db import SqlitePool


def _fmt_f64(v: Optional[float]) -> str:
    """Prints whole numbers without a trailing '.0' (100.0 -> "100",
    0.9 -> "0.9") — Python's str()/repr() always keeps the decimal point,
    so this needs to be explicit."""
    if v is None:
        return ""
    if v == int(v):
        return str(int(v))
    return repr(v)


async def to_csv(pool: SqlitePool, dataset: Dataset) -> str:
    if dataset is Dataset.INCIDENTS:
        return await _incidents_csv(pool)
    if dataset is Dataset.SESSIONS:
        return await _sessions_csv(pool)
    return await _agent_runs_csv(pool)


async def _incidents_csv(pool: SqlitePool) -> str:
    async with pool.acquire_cm() as conn:
        cursor = await conn.execute(
            "select id, title, started_at, ended_at, alert_name, source, fault_kind "
            "from incidents order by started_at desc"
        )
        rows = await cursor.fetchall()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "title", "started_at", "ended_at", "alert_name", "source", "fault_kind"])
    for r in rows:
        writer.writerow(
            [r["id"], r["title"], r["started_at"], r["ended_at"] or "", r["alert_name"], r["source"], r["fault_kind"] or ""]
        )
    return buf.getvalue()


async def _sessions_csv(pool: SqlitePool) -> str:
    async with pool.acquire_cm() as conn:
        cursor = await conn.execute(
            """
            select id, drill_id, operator_id, started_at, submitted_at,
                   score_total, score_correctness, score_evidence, score_speed, score_method
            from sessions order by started_at desc
            """
        )
        rows = await cursor.fetchall()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "drill_id",
            "operator_id",
            "started_at",
            "submitted_at",
            "score_total",
            "score_correctness",
            "score_evidence",
            "score_speed",
            "score_method",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r["id"],
                r["drill_id"],
                r["operator_id"],
                r["started_at"],
                r["submitted_at"] or "",
                _fmt_f64(r["score_total"]),
                _fmt_f64(r["score_correctness"]),
                _fmt_f64(r["score_evidence"]),
                _fmt_f64(r["score_speed"]),
                _fmt_f64(r["score_method"]),
            ]
        )
    return buf.getvalue()


async def _agent_runs_csv(pool: SqlitePool) -> str:
    async with pool.acquire_cm() as conn:
        cursor = await conn.execute(
            "select id, incident_id, root_cause, confidence, status, created_at, completed_at "
            "from investigations order by created_at desc"
        )
        rows = await cursor.fetchall()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "incident_id", "root_cause", "confidence", "status", "created_at", "completed_at"])
    for r in rows:
        writer.writerow(
            [
                r["id"],
                r["incident_id"],
                r["root_cause"] or "",
                _fmt_f64(r["confidence"]),
                r["status"],
                r["created_at"],
                r["completed_at"] or "",
            ]
        )
    return buf.getvalue()
