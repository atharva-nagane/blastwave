import json

import pytest

from blastwave_engine.agent import EvidenceEntry
from blastwave_engine.compiler import NoFaultKindError, compile_from_incident, persist
from blastwave_engine.db import connect


@pytest.mark.asyncio
async def test_compiles_a_diagnosed_incident_into_a_valid_drill():
    pool = await connect("sqlite::memory:")
    try:
        async with pool.acquire_cm() as conn:
            await conn.execute(
                "insert into incidents (id, title, started_at, alert_name, source, fault_kind) "
                "values (?, ?, ?, ?, 'injected', 'net_latency')",
                ("inc-1", "rate-svc latency spike", "2026-07-12T12:00:00Z", "HighLatency"),
            )

            chain = [
                EvidenceEntry(
                    tool="query_metrics",
                    input={"promql": "histogram_quantile(0.99, ...)"},
                    result={"max": 0.9},
                    inference="rate-svc p99 tripled after 14:02",
                )
            ]
            raw = json.dumps([e.model_dump() for e in chain])
            await conn.execute(
                "insert into investigations (id, incident_id, root_cause, confidence, evidence_chain, status) "
                "values (?, ?, ?, ?, ?, 'concluded')",
                ("inv-1", "inc-1", "network latency injected on a downstream dependency", 0.9, raw),
            )
            await conn.commit()

        drill = await compile_from_incident(pool, "inc-1")

        assert drill.fault_kind == "net_latency"
        assert drill.scenario_env == "ledger"
        assert drill.difficulty == "medium"
        assert drill.source_incident_id == "inc-1"
        assert drill.fault_params["target_service"] == "rate-svc"
        assert any("histogram_quantile" in e.query for e in drill.rubric.key_evidence)
        assert drill.rubric.acceptable_causes
        assert "latency injected" not in drill.narrative.lower()

        await persist(pool, drill)
        async with pool.acquire_cm() as conn:
            cursor = await conn.execute("select count(*) from drills where id = ?", (drill.id,))
            row = await cursor.fetchone()
        assert row[0] == 1
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_refuses_incident_without_fault_kind():
    pool = await connect("sqlite::memory:")
    try:
        async with pool.acquire_cm() as conn:
            await conn.execute(
                "insert into incidents (id, title, started_at, alert_name, source) "
                "values ('inc-2', 't', '2026-07-12T12:00:00Z', 'A', 'observed')"
            )
            await conn.commit()

        with pytest.raises(NoFaultKindError):
            await compile_from_incident(pool, "inc-2")
    finally:
        await pool.close()
