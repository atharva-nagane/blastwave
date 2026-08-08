import pytest

from blastwave_engine.db import connect
from blastwave_engine.runner import ScheduleEntry
from blastwave_engine.runner.schedule import next_state, update


def _fresh() -> ScheduleEntry:
    return ScheduleEntry(operator_id="op", fault_category="net_latency", ease=2.5, interval_days=1, due_date="", reps=0)


def test_a_high_score_lengthens_the_interval():
    s1 = next_state(_fresh(), 100.0)
    assert s1.reps == 1
    assert s1.interval_days == 1
    s2 = next_state(s1, 100.0)
    assert s2.interval_days == 6
    s3 = next_state(s2, 100.0)
    assert s3.interval_days > 6


def test_a_low_score_resets_to_one_day():
    s = next_state(_fresh(), 100.0)
    s = next_state(s, 100.0)
    failed = next_state(s, 20.0)
    assert failed.reps == 0
    assert failed.interval_days == 1
    assert failed.ease < s.ease


@pytest.mark.asyncio
async def test_update_persists_and_upserts():
    pool = await connect("sqlite::memory:")
    try:
        async with pool.acquire_cm() as conn:
            await conn.execute("insert into operators (id, name) values ('op', 'alice')")
            await conn.commit()

        a = await update(pool, "op", "net_latency", 100.0)
        assert a.reps == 1
        b = await update(pool, "op", "net_latency", 100.0)
        assert b.reps == 2

        async with pool.acquire_cm() as conn:
            cursor = await conn.execute("select count(*) from schedule")
            row = await cursor.fetchone()
        assert row[0] == 1
    finally:
        await pool.close()
