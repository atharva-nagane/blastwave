from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel

from blastwave_engine.db import SqlitePool


class AnalyticsError(Exception):
    pass


class UnknownDatasetError(AnalyticsError):
    def __init__(self, dataset: str) -> None:
        super().__init__(f"unknown dataset '{dataset}'")
        self.dataset = dataset


class Dataset(str, Enum):
    INCIDENTS = "incidents"
    SESSIONS = "sessions"
    AGENT_RUNS = "agent_runs"

    @classmethod
    def parse(cls, raw: str) -> "Dataset":
        try:
            return cls(raw)
        except ValueError as exc:
            raise UnknownDatasetError(raw) from exc


class OverviewCounts(BaseModel):
    open_incidents: int
    drills_available: int
    sessions_this_week: int
    weakest_fault_category: Optional[str] = None


async def overview_counts(pool: SqlitePool) -> OverviewCounts:
    async with pool.acquire_cm() as conn:
        cursor = await conn.execute("select count(*) from incidents where ended_at is null")
        open_incidents = (await cursor.fetchone())[0]

        cursor = await conn.execute("select count(*) from drills")
        drills_available = (await cursor.fetchone())[0]

        cursor = await conn.execute(
            "select count(*) from sessions where started_at >= datetime('now', '-7 days')"
        )
        sessions_this_week = (await cursor.fetchone())[0]

        cursor = await conn.execute(
            "select fault_category from schedule order by ease asc, interval_days asc limit 1"
        )
        row = await cursor.fetchone()
        weakest_fault_category = row[0] if row else None

    return OverviewCounts(
        open_incidents=open_incidents,
        drills_available=drills_available,
        sessions_this_week=sessions_this_week,
        weakest_fault_category=weakest_fault_category,
    )


class FaultVerificationRow(BaseModel):
    id: str
    fault_kind: str
    target_project: str
    expected_signature: str
    observed_signature: Optional[str] = None
    passed: bool
    run_at: str


async def fault_verification_table(pool: SqlitePool) -> list[FaultVerificationRow]:
    async with pool.acquire_cm() as conn:
        cursor = await conn.execute(
            "select id, fault_kind, target_project, expected_signature, observed_signature, passed, run_at "
            "from fault_verifications order by run_at desc"
        )
        rows = await cursor.fetchall()

    return [
        FaultVerificationRow(
            id=r["id"],
            fault_kind=r["fault_kind"],
            target_project=r["target_project"],
            expected_signature=r["expected_signature"],
            observed_signature=r["observed_signature"],
            passed=bool(r["passed"]),
            run_at=r["run_at"],
        )
        for r in rows
    ]
