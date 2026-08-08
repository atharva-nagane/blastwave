from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from blastwave_engine.analytics import (
    Dataset,
    FaultVerificationRow,
    OverviewCounts,
    UnknownDatasetError,
    fault_verification_table,
    overview_counts,
)
from blastwave_engine.analytics.export import to_csv
from blastwave_engine.api.auth import require_internal_token
from blastwave_engine.api.state import get_state

router = APIRouter(dependencies=[Depends(require_internal_token)])


@router.get("/analytics/export")
async def export(request: Request, dataset: str = Query(...), format: Optional[str] = Query(default=None)) -> Response:
    if format is not None and format != "csv":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST)

    try:
        parsed = Dataset.parse(dataset)
    except UnknownDatasetError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST) from exc

    state = get_state(request)
    try:
        csv_text = await to_csv(state.db, parsed)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{dataset}.csv"'},
    )


@router.get("/analytics/overview")
async def overview(request: Request) -> OverviewCounts:
    state = get_state(request)
    return await overview_counts(state.db)


@router.get("/analytics/faults")
async def faults(request: Request) -> list[FaultVerificationRow]:
    state = get_state(request)
    return await fault_verification_table(state.db)
