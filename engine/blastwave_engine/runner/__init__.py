"""§11 — drill runner, scorer, SM-2 scheduler. A session boots an isolated
sandbox (§8.2), injects the drill's fault, accepts the operator's diagnosis,
scores it (§11.2), tears the sandbox down (§8.3), and reschedules (§11.4)."""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel

from blastwave_engine.compiler import Rubric
from blastwave_engine.db import SqlitePool
from blastwave_engine.docker import Compose, ComposeError, Runtime

logger = logging.getLogger(__name__)

DRILL_FILE = "docker-compose.drill.yml"


class RunnerError(Exception):
    pass


class DrillNotFoundError(RunnerError):
    def __init__(self, drill_id: str) -> None:
        super().__init__(f"drill {drill_id} not found")
        self.drill_id = drill_id


class SessionNotFoundError(RunnerError):
    def __init__(self, session_id: str) -> None:
        super().__init__(f"session {session_id} not found or already submitted")
        self.session_id = session_id


class UnknownFaultKindError(RunnerError):
    def __init__(self, drill_id: str, fault_kind: str) -> None:
        super().__init__(f"drill {drill_id} has an unknown fault kind '{fault_kind}'")
        self.drill_id = drill_id
        self.fault_kind = fault_kind


class NotADrillProjectError(RunnerError):
    def __init__(self, project: str) -> None:
        super().__init__(f"refusing to operate on non-drill project '{project}'")
        self.project = project


class DiagnosisSubmission(BaseModel):
    root_cause: str
    mitigation_action: str
    evidence_cited: list[str]


class ScoreBreakdown(BaseModel):
    correctness: float
    evidence: float
    speed: float
    method: float
    total: float


class ScheduleEntry(BaseModel):
    """§11.4 SM-2 state per (operator, fault-category)."""

    operator_id: str
    fault_category: str
    ease: float
    interval_days: int
    due_date: str
    reps: int


class StartedSession(BaseModel):
    session_id: str
    project: str
    narrative: str


class SessionResult(BaseModel):
    score: ScoreBreakdown
    answer_key: str
    schedule: ScheduleEntry


@dataclass
class _ActiveSession:
    project: str
    fault_kind: str
    fault_params: dict[str, Any]
    target_service: str
    handle: Any  # fault.FaultHandle
    started_at: datetime


def _drill_compose(project: str, demo_dir: str, drill_file: str) -> Compose:
    if not project.startswith("drill-"):
        raise NotADrillProjectError(project)
    return Compose(project=project, dir=demo_dir, file=drill_file)


class Runner:
    def __init__(self, pool: SqlitePool, runtime: Runtime, demo_dir: str) -> None:
        self.pool = pool
        self.runtime = runtime
        self.demo_dir = demo_dir
        self.drill_file = DRILL_FILE
        self._active: dict[str, _ActiveSession] = {}

    async def start_session(self, drill_id: str, operator_id: str) -> StartedSession:
        from blastwave_engine import fault as fault_mod

        async with self.pool.acquire_cm() as conn:
            cursor = await conn.execute(
                "select fault_kind, fault_params, narrative from drills where id = ?", (drill_id,)
            )
            row = await cursor.fetchone()
        if row is None:
            raise DrillNotFoundError(drill_id)

        fault_kind = row["fault_kind"]
        fault_params: dict[str, Any] = json.loads(row["fault_params"])
        narrative = row["narrative"]
        target_service = fault_params.get("target_service") or "rate-svc"

        async with self.pool.acquire_cm() as conn:
            await conn.execute(
                "insert or ignore into operators (id, name) values (?, ?)", (operator_id, operator_id)
            )
            await conn.commit()

        project = f"drill-{uuid.uuid4()}"
        compose = _drill_compose(project, self.demo_dir, self.drill_file)

        try:
            await compose.boot(150)
            injector = fault_mod.build_injector(fault_kind, fault_params, self.runtime)
            if injector is None:
                raise UnknownFaultKindError(drill_id, fault_kind)
            ctx = await fault_mod.resolve_target(self.runtime, project, target_service)
            handle = await injector.inject(ctx)
        except Exception:
            try:
                await compose.down(True)
            except ComposeError:
                pass
            raise

        session_id = str(uuid.uuid4())
        started_at = datetime.now(timezone.utc)
        async with self.pool.acquire_cm() as conn:
            await conn.execute(
                "insert into sessions (id, drill_id, operator_id, started_at) values (?, ?, ?, ?)",
                (session_id, drill_id, operator_id, started_at.isoformat()),
            )
            await conn.commit()

        self._active[session_id] = _ActiveSession(
            project=project,
            fault_kind=fault_kind,
            fault_params=fault_params,
            target_service=target_service,
            handle=handle,
            started_at=started_at,
        )

        return StartedSession(session_id=session_id, project=project, narrative=narrative)

    async def submit_diagnosis(self, session_id: str, submission: DiagnosisSubmission) -> SessionResult:
        from blastwave_engine.runner.schedule import update as schedule_update
        from blastwave_engine.runner.scorer import score as score_fn

        session = self._active.pop(session_id, None)
        if session is None:
            raise SessionNotFoundError(session_id)

        elapsed = max(int((datetime.now(timezone.utc) - session.started_at).total_seconds()), 0)

        async with self.pool.acquire_cm() as conn:
            cursor = await conn.execute(
                "select drill_id, operator_id, "
                "(select rubric from drills where id = sessions.drill_id) as rubric "
                "from sessions where id = ?",
                (session_id,),
            )
            row = await cursor.fetchone()
        operator_id = row["operator_id"]
        rubric = Rubric.model_validate_json(row["rubric"])

        result_score = score_fn(submission, rubric, elapsed)

        await self._clear_and_teardown(session)

        async with self.pool.acquire_cm() as conn:
            await conn.execute(
                """
                update sessions set submitted_at = ?, root_cause_submitted = ?, mitigation_action = ?,
                    evidence_cited = ?, score_correctness = ?, score_evidence = ?, score_speed = ?,
                    score_method = ?, score_total = ?
                where id = ?
                """,
                (
                    datetime.now(timezone.utc).isoformat(),
                    submission.root_cause,
                    submission.mitigation_action,
                    json.dumps(submission.evidence_cited),
                    result_score.correctness,
                    result_score.evidence,
                    result_score.speed,
                    result_score.method,
                    result_score.total,
                    session_id,
                ),
            )
            await conn.commit()

        schedule_entry = await schedule_update(self.pool, operator_id, session.fault_kind, result_score.total)
        key = _answer_key(rubric)

        return SessionResult(score=result_score, answer_key=key, schedule=schedule_entry)

    async def _clear_and_teardown(self, session: _ActiveSession) -> None:
        from blastwave_engine import fault as fault_mod

        injector = fault_mod.build_injector(session.fault_kind, session.fault_params, self.runtime)
        if injector is not None:
            try:
                ctx = await fault_mod.resolve_target(self.runtime, session.project, session.target_service)
                await injector.clear(session.handle, ctx)
            except fault_mod.FaultError:
                pass
        try:
            compose = _drill_compose(session.project, self.demo_dir, self.drill_file)
            await compose.down(True)
        except (NotADrillProjectError, ComposeError) as exc:
            logger.error("sandbox teardown failed for project %s: %s", session.project, exc)

    async def reap_orphans(self) -> int:
        """§8.3: on startup, tear down any drill-* project a previous run
        orphaned."""
        from blastwave_engine.docker.compose import list_drill_projects

        reaped = 0
        for project in await list_drill_projects():
            try:
                compose = _drill_compose(project, self.demo_dir, self.drill_file)
                await compose.down(True)
                reaped += 1
            except (NotADrillProjectError, ComposeError):
                pass
        return reaped


def _answer_key(rubric: Rubric) -> str:
    out = f"Root cause: {rubric.true_root_cause}\n\nKey evidence to find:\n"
    for hint in rubric.key_evidence:
        out += f"- {hint.description}\n"
    out += f"\nTarget mitigation time: {rubric.target_mitigation_seconds}s\n"
    return out
