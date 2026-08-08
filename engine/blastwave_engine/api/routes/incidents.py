from __future__ import annotations

import json
import uuid
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from blastwave_engine.api.auth import require_internal_token
from blastwave_engine.api.state import AppState, get_state
from blastwave_engine.live import InjectedIncident, LiveError, NotActiveError, UnknownFaultKindError

router = APIRouter(dependencies=[Depends(require_internal_token)])


class Incident(BaseModel):
    id: str
    title: str
    started_at: str
    ended_at: Optional[str] = None
    alert_name: str
    source: str
    fault_kind: Optional[str] = None
    created_at: str


class CreateIncident(BaseModel):
    title: str
    started_at: str
    alert_name: str
    source: str
    fault_kind: Optional[str] = None


class InjectRequest(BaseModel):
    fault_kind: str
    alert_name: str = "ManualInjection"


class InvestigationView(BaseModel):
    root_cause: Optional[str] = None
    confidence: Optional[float] = None
    evidence_chain: list[Any] = []
    postmortem: Optional[str] = None
    status: str
    completed_at: Optional[str] = None


async def _fetch_incident(state: AppState, incident_id: str) -> Optional[Incident]:
    async with state.db.acquire_cm() as conn:
        cursor = await conn.execute("select * from incidents where id = ?", (incident_id,))
        row = await cursor.fetchone()
    return Incident(**dict(row)) if row is not None else None


@router.get("/incidents")
async def list_incidents(request: Request) -> list[Incident]:
    state = get_state(request)
    async with state.db.acquire_cm() as conn:
        cursor = await conn.execute("select * from incidents order by started_at desc")
        rows = await cursor.fetchall()
    return [Incident(**dict(r)) for r in rows]


@router.post("/incidents")
async def create_incident(request: Request, body: CreateIncident) -> Incident:
    state = get_state(request)
    incident_id = str(uuid.uuid4())
    async with state.db.acquire_cm() as conn:
        await conn.execute(
            "insert into incidents (id, title, started_at, alert_name, source, fault_kind) values (?, ?, ?, ?, ?, ?)",
            (incident_id, body.title, body.started_at, body.alert_name, body.source, body.fault_kind),
        )
        await conn.commit()
    incident = await _fetch_incident(state, incident_id)
    assert incident is not None
    return incident


@router.post("/incidents/inject")
async def inject(request: Request, body: InjectRequest) -> InjectedIncident:
    """§6.2 live plane: inject a fault into the running `ledger` stack and
    open an incident. This is the only operator-facing path allowed to
    touch the live stack (§8.5)."""
    state = get_state(request)
    try:
        return await state.live.inject(body.fault_kind, body.alert_name)
    except UnknownFaultKindError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except LiveError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


@router.get("/incidents/{incident_id}")
async def get_incident(request: Request, incident_id: str) -> Incident:
    state = get_state(request)
    incident = await _fetch_incident(state, incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return incident


@router.post("/incidents/{incident_id}/resolve", status_code=status.HTTP_204_NO_CONTENT)
async def resolve(request: Request, incident_id: str) -> None:
    state = get_state(request)
    try:
        await state.live.resolve(incident_id)
    except NotActiveError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except LiveError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


@router.get("/incidents/{incident_id}/investigation")
async def investigation(request: Request, incident_id: str) -> InvestigationView:
    state = get_state(request)
    async with state.db.acquire_cm() as conn:
        cursor = await conn.execute(
            "select root_cause, confidence, evidence_chain, postmortem, status, completed_at "
            "from investigations where incident_id = ? order by created_at desc limit 1",
            (incident_id,),
        )
        row = await cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    try:
        chain = json.loads(row["evidence_chain"])
    except (json.JSONDecodeError, TypeError):
        chain = []

    return InvestigationView(
        root_cause=row["root_cause"],
        confidence=row["confidence"],
        evidence_chain=chain,
        postmortem=row["postmortem"],
        status=row["status"],
        completed_at=row["completed_at"],
    )
