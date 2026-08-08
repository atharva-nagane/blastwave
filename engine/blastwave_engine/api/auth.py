from __future__ import annotations

from typing import Optional

from fastapi import Header, HTTPException, Request, status

from blastwave_engine.api.state import get_state


async def require_internal_token(request: Request, authorization: Optional[str] = Header(default=None)) -> None:
    """Node authenticates the browser; this checks that the request
    actually came from Node (or another trusted internal caller) via a
    shared secret, since this service binds loopback but defense in depth
    is cheap."""
    state = get_state(request)
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[len("Bearer ") :]
    if token != state.config.internal_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
