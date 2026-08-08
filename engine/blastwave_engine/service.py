"""Entrypoint for `uvicorn blastwave_engine.service:app`. Binds to
127.0.0.1 only — this internal API is never meant to be reachable from
outside the host; the Node/Express gateway is the public surface."""

from blastwave_engine.api.app import create_app

app = create_app()
