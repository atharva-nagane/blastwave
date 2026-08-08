import httpx
import pytest
import pytest_asyncio

from blastwave_engine.agent.tools import InjectionLog
from blastwave_engine.api.app import create_app
from blastwave_engine.api.state import AppState
from blastwave_engine.config import Config
from blastwave_engine.db import connect
from blastwave_engine.live import LiveIncidents
from blastwave_engine.runner import Runner

INTERNAL_TOKEN = "test-internal-token"
AUTH = {"Authorization": f"Bearer {INTERNAL_TOKEN}"}


def _config() -> Config:
    return Config(
        database_url="sqlite::memory:",
        prometheus_url="http://localhost:9090",
        loki_url="http://localhost:3100",
        operator_token="op-token",
        internal_token=INTERNAL_TOKEN,
    )


async def _state_factory() -> AppState:
    # No live Docker daemon in this environment — routes exercised here
    # (incidents CRUD, drill compilation, analytics) never touch `runtime`.
    # Sessions and the investigate happy-path need the live demo stack and
    # are covered by the end-to-end checkpoint instead.
    cfg = _config()
    db = await connect(cfg.database_url)
    runtime = None
    runner = Runner(db, runtime, "demo")
    injection_log = InjectionLog()
    live = LiveIncidents(db, runtime, injection_log)
    return AppState(db=db, config=cfg, runtime=runtime, runner=runner, live=live, injection_log=injection_log)


@pytest_asyncio.fixture
async def client():
    app = create_app(state_factory=_state_factory)
    # httpx.ASGITransport doesn't send lifespan startup/shutdown events on
    # its own, so drive the app's lifespan context manually to get
    # app.state.blastwave populated before requests are sent.
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


@pytest.mark.asyncio
async def test_health_requires_no_auth(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.text == "ok"


@pytest.mark.asyncio
async def test_missing_token_is_401(client):
    resp = await client.get("/incidents")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_wrong_token_is_401(client):
    resp = await client.get("/incidents", headers={"Authorization": "Bearer wrong"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_incident_create_list_get(client):
    create_resp = await client.post(
        "/incidents",
        headers=AUTH,
        json={
            "title": "Test incident",
            "started_at": "2026-01-01T00:00:00Z",
            "alert_name": "Alert",
            "source": "observed",
        },
    )
    assert create_resp.status_code == 200
    incident = create_resp.json()
    assert incident["title"] == "Test incident"
    assert incident["fault_kind"] is None

    list_resp = await client.get("/incidents", headers=AUTH)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    get_resp = await client.get(f"/incidents/{incident['id']}", headers=AUTH)
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == incident["id"]


@pytest.mark.asyncio
async def test_get_missing_incident_is_404(client):
    resp = await client.get("/incidents/does-not-exist", headers=AUTH)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_investigate_missing_incident_is_404(client):
    resp = await client.post("/investigate", headers=AUTH, json={"incident_id": "nope"})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_compile_drill_from_incident(client):
    create_resp = await client.post(
        "/incidents",
        headers=AUTH,
        json={
            "title": "Latency spike",
            "started_at": "2026-01-01T00:00:00Z",
            "alert_name": "Alert",
            "source": "injected",
            "fault_kind": "net_latency",
        },
    )
    incident_id = create_resp.json()["id"]

    compile_resp = await client.post("/drills", headers=AUTH, json={"incident_id": incident_id})
    assert compile_resp.status_code == 200
    drill = compile_resp.json()
    assert drill["fault_kind"] == "net_latency"
    assert drill["source_incident_id"] == incident_id

    list_resp = await client.get("/drills", headers=AUTH)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1


@pytest.mark.asyncio
async def test_compile_drill_missing_fault_kind_is_422(client):
    create_resp = await client.post(
        "/incidents",
        headers=AUTH,
        json={"title": "T", "started_at": "2026-01-01T00:00:00Z", "alert_name": "A", "source": "observed"},
    )
    incident_id = create_resp.json()["id"]
    resp = await client.post("/drills", headers=AUTH, json={"incident_id": incident_id})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_analytics_overview_empty(client):
    resp = await client.get("/analytics/overview", headers=AUTH)
    assert resp.status_code == 200
    body = resp.json()
    assert body["open_incidents"] == 0
    assert body["drills_available"] == 0


@pytest.mark.asyncio
async def test_analytics_export_incidents_csv(client):
    resp = await client.get("/analytics/export", headers=AUTH, params={"dataset": "incidents"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert "id,title,started_at" in resp.text


@pytest.mark.asyncio
async def test_analytics_export_unknown_dataset_is_400(client):
    resp = await client.get("/analytics/export", headers=AUTH, params={"dataset": "bogus"})
    assert resp.status_code == 400
