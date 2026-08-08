import pytest

from blastwave_engine.analytics import Dataset, UnknownDatasetError, overview_counts
from blastwave_engine.analytics.export import to_csv
from blastwave_engine.db import connect


@pytest.mark.asyncio
async def test_overview_counts_empty_db():
    pool = await connect("sqlite::memory:")
    try:
        counts = await overview_counts(pool)
        assert counts.open_incidents == 0
        assert counts.drills_available == 0
        assert counts.sessions_this_week == 0
        assert counts.weakest_fault_category is None
    finally:
        await pool.close()


def test_dataset_parse_known_values():
    assert Dataset.parse("incidents") is Dataset.INCIDENTS
    assert Dataset.parse("sessions") is Dataset.SESSIONS
    assert Dataset.parse("agent_runs") is Dataset.AGENT_RUNS


def test_dataset_parse_unknown_raises():
    with pytest.raises(UnknownDatasetError):
        Dataset.parse("bogus")


@pytest.mark.asyncio
async def test_incidents_csv_roundtrip():
    pool = await connect("sqlite::memory:")
    try:
        async with pool.acquire_cm() as conn:
            await conn.execute(
                "insert into incidents (id, title, started_at, alert_name, source, fault_kind) "
                "values ('i1', 'Title', '2026-01-01T00:00:00Z', 'Alert', 'injected', 'net_latency')"
            )
            await conn.commit()

        csv_text = await to_csv(pool, Dataset.INCIDENTS)
        lines = csv_text.strip().splitlines()
        assert lines[0] == "id,title,started_at,ended_at,alert_name,source,fault_kind"
        assert lines[1] == "i1,Title,2026-01-01T00:00:00Z,,Alert,injected,net_latency"
    finally:
        await pool.close()
