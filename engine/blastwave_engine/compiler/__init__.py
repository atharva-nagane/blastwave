from __future__ import annotations

import json
import uuid
from typing import Any, Optional

from pydantic import BaseModel

from blastwave_engine.agent import EvidenceEntry
from blastwave_engine.db import SqlitePool
from blastwave_engine.fault import describe_kind

SCENARIO_ENV = "ledger"
"""v1 uses the Ledger stack as the universal scenario (§10.3); the fault is
what varies. Deriving custom scenario envs is a §14 placeholder."""


class CompilerError(Exception):
    pass


class IncidentNotFoundError(CompilerError):
    def __init__(self, incident_id: str) -> None:
        super().__init__(f"incident {incident_id} not found")
        self.incident_id = incident_id


class NoFaultKindError(CompilerError):
    def __init__(self, incident_id: str) -> None:
        super().__init__(f"incident {incident_id} has no fault_kind; cannot compile a drill from it")
        self.incident_id = incident_id


class UnknownFaultKindError(CompilerError):
    def __init__(self, fault_kind: str) -> None:
        super().__init__(f"unknown fault kind '{fault_kind}'")
        self.fault_kind = fault_kind


class EvidenceHint(BaseModel):
    description: str
    query: str = ""


class Rubric(BaseModel):
    true_root_cause: str
    key_evidence: list[EvidenceHint]
    target_mitigation_seconds: int
    acceptable_causes: list[str]


class Drill(BaseModel):
    id: str
    title: str
    difficulty: str
    scenario_env: str
    fault_kind: str
    fault_params: dict[str, Any]
    rubric: Rubric
    narrative: str
    source_incident_id: Optional[str] = None


async def compile_from_incident(pool: SqlitePool, incident_id: str) -> Drill:
    async with pool.acquire_cm() as conn:
        cursor = await conn.execute(
            "select title, fault_kind from incidents where id = ?", (incident_id,)
        )
        row = await cursor.fetchone()
    if row is None:
        raise IncidentNotFoundError(incident_id)

    incident_title, fault_kind = row["title"], row["fault_kind"]
    if not fault_kind:
        raise NoFaultKindError(incident_id)
    if describe_kind(fault_kind) is None:
        raise UnknownFaultKindError(fault_kind)

    chain = await _latest_evidence_chain(pool, incident_id)

    return build_drill(fault_kind, title_for(fault_kind, incident_title), chain, incident_id)


async def _latest_evidence_chain(pool: SqlitePool, incident_id: str) -> list[EvidenceEntry]:
    async with pool.acquire_cm() as conn:
        cursor = await conn.execute(
            "select evidence_chain from investigations where incident_id = ? order by created_at desc limit 1",
            (incident_id,),
        )
        row = await cursor.fetchone()
    if row is None:
        return []
    raw = json.loads(row["evidence_chain"])
    return [EvidenceEntry.model_validate(e) for e in raw]


def build_drill(
    fault_kind: str,
    title: str,
    chain: list[EvidenceEntry],
    source_incident_id: Optional[str] = None,
) -> Drill:
    desc = describe_kind(fault_kind)
    if desc is None:
        raise UnknownFaultKindError(fault_kind)

    key_evidence: list[EvidenceHint] = [EvidenceHint(description=e, query="") for e in desc.key_evidence]

    # §10.3: the sharpest hints are the actual queries the agent found
    # decisive, so fold the investigation's metric/log tool calls in.
    for entry in chain:
        if entry.tool in ("query_metrics", "query_logs"):
            key_evidence.append(EvidenceHint(description=entry.inference, query=_query_string(entry.input)))

    return Drill(
        id=str(uuid.uuid4()),
        title=title,
        difficulty=difficulty_for(fault_kind, len(chain)),
        scenario_env=SCENARIO_ENV,
        fault_kind=fault_kind,
        fault_params=default_fault_params(fault_kind),
        rubric=Rubric(
            true_root_cause=desc.true_root_cause,
            key_evidence=key_evidence,
            target_mitigation_seconds=desc.target_mitigation_seconds,
            acceptable_causes=acceptable_causes(fault_kind),
        ),
        narrative=narrative_for(fault_kind),
        source_incident_id=source_incident_id,
    )


def _query_string(input_: Any) -> str:
    if isinstance(input_, dict):
        v = input_.get("promql") or input_.get("logql")
        if isinstance(v, str):
            return v
    return json.dumps(input_)


async def persist(pool: SqlitePool, drill: Drill) -> None:
    async with pool.acquire_cm() as conn:
        await conn.execute(
            """
            insert into drills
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
        await conn.commit()


def difficulty_for(fault_kind: str, hops: int) -> str:
    """Difficulty is fault subtlety adjusted by how many evidence hops the
    investigation needed (§10.3): a subtle fault or a long trail is
    harder."""
    subtlety = {
        "process_kill": 1,
        "net_latency": 2,
        "cpu_pressure": 2,
        "mem_pressure": 2,
        "dependency_fault": 2,
        "net_loss": 3,
    }.get(fault_kind, 2)
    score = subtlety + (1 if hops > 5 else 0)
    if score <= 1:
        return "easy"
    if score == 2:
        return "medium"
    return "hard"


def default_fault_params(fault_kind: str) -> dict[str, Any]:
    """The target service is carried in fault_params because the runner
    resolves it against the sandbox before constructing the injector; the
    injector-specific parameters mirror the M2 verification defaults.
    Shared with the live-incident plane so an injected incident and the
    drill compiled from it use identical parameters."""
    return {
        "net_latency": {"target_service": "rate-svc", "delay_ms": 400, "jitter_ms": 20},
        "net_loss": {"target_service": "rate-svc", "loss_pct": 40},
        "cpu_pressure": {"target_service": "ledger-api", "nano_cpus": 10_000_000},
        "mem_pressure": {"target_service": "ledger-api", "memory_bytes": 134_217_728},
        "process_kill": {"target_service": "rate-svc"},
        "dependency_fault": {"target_service": "ledger-cache"},
    }.get(fault_kind, {})


def title_for(fault_kind: str, incident_title: Optional[str] = None) -> str:
    if incident_title:
        return incident_title
    return {
        "net_latency": "Downstream latency on rate-svc",
        "net_loss": "Flaky rate-svc (packet loss)",
        "cpu_pressure": "API CPU saturation",
        "mem_pressure": "API memory pressure",
        "process_kill": "rate-svc crash",
        "dependency_fault": "Cache dependency outage",
    }.get(fault_kind, "Unknown fault")


def narrative_for(fault_kind: str) -> str:
    """User-facing symptom report shown when the drill starts — never the
    cause."""
    return {
        "net_latency": (
            "Users report that transfers and rate lookups feel sluggish. No errors yet, just slow — "
            "the API's p99 is climbing."
        ),
        "net_loss": (
            "Rate lookups are intermittently slow, with the occasional failure. Most requests are fine; "
            "some hang for seconds."
        ),
        "cpu_pressure": (
            "The API went slow across the board — every endpoint is affected, not only the ones that "
            "call downstream."
        ),
        "mem_pressure": "The API has started returning errors and restarting. Something looks memory-related.",
        "process_kill": "Rate lookups are failing outright — users are getting errors, not slowness.",
        "dependency_fault": (
            "Balance and rate endpoints are throwing 500s. Something the API depends on appears to be down."
        ),
    }.get(fault_kind, "The service is misbehaving; diagnose it.")


def acceptable_causes(fault_kind: str) -> list[str]:
    return {
        "net_latency": [
            "network latency on rate-svc",
            "slow downstream dependency",
            "high latency calling the exchange-rate service",
        ],
        "net_loss": [
            "packet loss to rate-svc",
            "flaky network to the downstream",
            "network drops on the rate-service link",
        ],
        "cpu_pressure": [
            "CPU throttling on ledger-api",
            "CPU saturation on the API",
            "the API container is CPU-starved",
        ],
        "mem_pressure": [
            "memory limit too low on ledger-api",
            "OOM / memory pressure on the API",
            "the API is running out of memory",
        ],
        "process_kill": ["rate-svc process died", "the rate service crashed", "rate-svc is down"],
        "dependency_fault": ["the cache is down", "redis/ledger-cache is unavailable", "a dependency outage"],
    }.get(fault_kind, [])
