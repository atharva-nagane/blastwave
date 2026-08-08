import pytest

from blastwave_engine.db import connect


@pytest.mark.asyncio
async def test_migrations_apply_cleanly():
    pool = await connect("sqlite::memory:")
    try:
        async with pool.acquire_cm() as conn:
            cursor = await conn.execute("select count(*) from incidents")
            row = await cursor.fetchone()
        assert row[0] == 0
    finally:
        await pool.close()
