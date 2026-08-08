from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from blastwave_engine.db import SqlitePool
from blastwave_engine.runner import ScheduleEntry

MIN_EASE = 1.3


def _round_half_away_from_zero(x: float) -> float:
    """Round-half-away-from-zero. Python's builtin round() uses banker's
    rounding, which silently disagrees at exact .5 boundaries —
    load-bearing here since score totals can land exactly on them
    (e.g. 50 / 20.0 == 2.5)."""
    return math.floor(x + 0.5) if x >= 0 else math.ceil(x - 0.5)


def next_state(prev: ScheduleEntry, score_total: float) -> ScheduleEntry:
    """SM-2 (§11.4). Score 0-100 maps to a 0-5 quality; a low score resets
    the interval so a weak category resurfaces tomorrow, a high score
    stretches it."""
    q = max(0.0, min(5.0, _round_half_away_from_zero(score_total / 20.0)))

    if q < 3.0:
        reps, interval_days = 0, 1
    else:
        reps = prev.reps + 1
        if reps == 1:
            interval_days = 1
        elif reps == 2:
            interval_days = 6
        else:
            interval_days = int(_round_half_away_from_zero(prev.interval_days * prev.ease))

    ease = max(prev.ease + (0.1 - (5.0 - q) * (0.08 + (5.0 - q) * 0.02)), MIN_EASE)
    due_date = (datetime.now(timezone.utc) + timedelta(days=interval_days)).isoformat()

    return ScheduleEntry(
        operator_id=prev.operator_id,
        fault_category=prev.fault_category,
        ease=ease,
        interval_days=interval_days,
        due_date=due_date,
        reps=reps,
    )


async def update(pool: SqlitePool, operator_id: str, fault_category: str, score_total: float) -> ScheduleEntry:
    async with pool.acquire_cm() as conn:
        cursor = await conn.execute(
            "select ease, interval_days, reps from schedule where operator_id = ? and fault_category = ?",
            (operator_id, fault_category),
        )
        row = await cursor.fetchone()

    if row is not None:
        prev = ScheduleEntry(
            operator_id=operator_id,
            fault_category=fault_category,
            ease=row["ease"],
            interval_days=row["interval_days"],
            due_date="",
            reps=row["reps"],
        )
    else:
        prev = ScheduleEntry(
            operator_id=operator_id, fault_category=fault_category, ease=2.5, interval_days=1, due_date="", reps=0
        )

    next_entry = next_state(prev, score_total)

    async with pool.acquire_cm() as conn:
        await conn.execute(
            """
            insert into schedule (operator_id, fault_category, ease, interval_days, due_date, reps)
            values (?, ?, ?, ?, ?, ?)
            on conflict(operator_id, fault_category) do update set
                ease = excluded.ease, interval_days = excluded.interval_days,
                due_date = excluded.due_date, reps = excluded.reps
            """,
            (
                next_entry.operator_id,
                next_entry.fault_category,
                next_entry.ease,
                next_entry.interval_days,
                next_entry.due_date,
                next_entry.reps,
            ),
        )
        await conn.commit()

    return next_entry
