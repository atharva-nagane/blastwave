import pytest

from blastwave_engine.compiler.seed import SEED_KINDS, load, seed_drills
from blastwave_engine.db import connect


@pytest.mark.asyncio
async def test_seed_drills_load_and_are_idempotent():
    pool = await connect("sqlite::memory:")
    try:
        first = await load(pool)
        assert first == len(SEED_KINDS)

        second = await load(pool)
        assert second == 0, "re-loading seed drills must be idempotent"

        async with pool.acquire_cm() as conn:
            cursor = await conn.execute("select count(*) from drills")
            row = await cursor.fetchone()
        assert row[0] == len(SEED_KINDS)
    finally:
        await pool.close()


def test_every_seed_drill_is_valid():
    for drill in seed_drills():
        assert drill.scenario_env == "ledger"
        assert drill.fault_params.get("target_service") is not None
        assert drill.rubric.true_root_cause
        assert drill.difficulty in ("easy", "medium", "hard")
