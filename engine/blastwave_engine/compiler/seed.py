from __future__ import annotations

import json

from blastwave_engine.compiler import Drill, build_drill, title_for
from blastwave_engine.db import SqlitePool

SEED_KINDS = [
    "net_latency",
    "net_loss",
    "cpu_pressure",
    "mem_pressure",
    "process_kill",
    "dependency_fault",
]


def seed_drills() -> list[Drill]:
    """Hand-authored drills (§10.4) so the trainer works on day one before
    any real incident exists. Stable ids keep load idempotent."""
    drills = []
    for kind in SEED_KINDS:
        drill = build_drill(kind, title_for(kind, None), [], None)
        drill = drill.model_copy(update={"id": f"seed-{kind}"})
        drills.append(drill)
    return drills


async def load(pool: SqlitePool) -> int:
    inserted = 0
    async with pool.acquire_cm() as conn:
        for drill in seed_drills():
            cursor = await conn.execute(
                """
                insert or ignore into drills
                    (id, title, difficulty, scenario_env, fault_kind, fault_params, rubric, narrative, source_incident_id)
                values (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    drill.id,
                    drill.title,
                    drill.difficulty,
                    drill.scenario_env,
                    drill.fault_kind,
                    json.dumps(drill.fault_params),
                    drill.rubric.model_dump_json(),
                    drill.narrative,
                    drill.source_incident_id,
                ),
            )
            inserted += cursor.rowcount if cursor.rowcount and cursor.rowcount > 0 else 0
        await conn.commit()
    return inserted
