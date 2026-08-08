# Blastwave (Python + Node/Express + React)

**Turns a production incident into a replayable, scored training drill.**

Blastwave investigates a real failure, writes a verified postmortem, and compiles the incident into an isolated drill that engineers can practice diagnosing — scored on speed, accuracy, and method, with weak spots resurfacing on spaced repetition.

Built as a full-stack system across **Python, Node/Express, and plain JavaScript**, with each layer doing real work rather than one just wrapping another.

- **Investigate** — a verify-then-conclude RCA loop forms hypotheses, queries real observability data (Prometheus, Loki, container state) through read-only tools, and converges on a root cause where *every claim cites the query that supports it*.
- **Write** — a structured, blameless postmortem generated from the verified evidence chain.
- **Compile** — the incident becomes a **drill**: an isolated sandbox + an injected fault that recreates the *shape* of the failure + a rubric. An engineer practices diagnosing it, gets scored, and the weak skills resurface on spaced repetition.

> The name states the discipline: understand the wave, **contain the blast radius**, and practise inside it safely. Every injected fault is contained in code to a single sandbox and can never reach the live system or another drill.

---

## Architecture

```
   operator / ──────▶ ┌──────────────────────────┐         ┌─────────────────────────────┐
   dashboard   HTTP    │   NODE / EXPRESS GATEWAY │  HTTP   │     PYTHON ENGINE (FastAPI)  │
   (React,            │   :8080  (public)        │────────▶│     :9091 (loopback only)    │
    plain JS)          │                          │ internal│                              │
                       │  auth · CORS · logging   │  token  │  ┌────────────┐ ┌──────────┐ │
                       │  routes → proxy to engine│         │  │ RCA loop   │ │ Fault    │ │
                       └──────────────────────────┘         │  │ (6 tools)  │ │ engine   │ │
                                                              │  └─────┬──────┘ └────┬─────┘ │
                                                              │  ┌─────┴──────┐ ┌────┴─────┐ │
                                                              │  │ Compiler   │ │ Runner + │ │
                                                              │  │            │ │ scorer + │ │
                                                              │  │            │ │ SM-2     │ │
                                                              │  └────────────┘ └──────────┘ │
                                                              │  ┌──────────────────────────┐ │
                                                              │  │ SQLite: incidents, drills,│ │
                                                              │  │ sessions, schedule, ...   │ │
                                                              │  └──────────────────────────┘ │
                                                              └────────┬──────────┬───────────┘
                                                                Prometheus      Docker daemon
                                                                    ▲         (demo stack +
                                                              ┌─────┴──────────┐ drill sandboxes)
                                                              │ DEMO STACK:     │
                                                              │ "Ledger" FastAPI│
                                                              │ + Postgres +    │
                                                              │ Redis + rate-svc│
                                                              └─────────────────┘

   LLM calls ──▶ configurable provider (or deterministic heuristic reasoner, keyless default)
```

**Why two backend services instead of one:** the Python engine owns SQLite, Docker, and the RCA loop — it is the single writer and the only process that talks to Docker. Node/Express is a real gateway, not a passthrough shim: it owns public-facing auth, CORS, request logging, and the route table, and proxies to the Python engine's internal API. This mirrors a gateway-plus-backend-service pattern that shows up constantly in real systems, and means both services are doing real work, not one just wrapping the other.

Two planes, one engine:
- **Live plane** — inject a fault into a running stack, the RCA loop investigates the real system and writes a postmortem.
- **Drill plane** — the runner boots an isolated sandbox copy, injects the drill's fault, and scores a human's diagnosis.

---

## Quickstart

**Prerequisites:** Docker, Python 3.12+, Node 18+.

Run the Python engine with its working directory at **this repo's root** — the demo stack and drill sandboxes are located via a relative `demo` path, and `blastwave.db` is created there too.

```bash
# 1. Bring up the Ledger demo stack + observability
cd demo && docker compose --profile demo up -d --build && cd ..

# 2. Set up and run the Python engine
cd engine
python -m venv .venv && .venv/Scripts/pip install -e ".[dev]"   # .venv/bin/pip on macOS/Linux
cd ..   # cwd matters — see note above
BLASTWAVE_OPERATOR_TOKEN=dev-token BLASTWAVE_INTERNAL_TOKEN=dev-internal-token \
  engine/.venv/Scripts/python -m uvicorn blastwave_engine.service:app --host 127.0.0.1 --port 9091

# 3. Run the Node/Express gateway (new terminal)
cd api && npm install
BLASTWAVE_OPERATOR_TOKEN=dev-token BLASTWAVE_INTERNAL_TOKEN=dev-internal-token npm start

# 4. Run the dashboard (new terminal)
cd dashboard-js && npm install && npm run dev   # http://localhost:5173

# 5. (optional) measure the RCA loop's diagnosis accuracy against known faults
cd engine && .venv/Scripts/blastwave-eval
```

Everything defaults to a local SQLite file, a local Docker socket, and Prometheus/Loki on `:9090`/`:3100` (both started by the demo stack). No LLM API key is required — the RCA loop falls back to a deterministic heuristic reasoner. See `engine/.env.example`, `api/.env.example`, `dashboard-js/.env.example` for the full list of config options, including how to point the RCA loop at an LLM provider.

> **Port note:** the internal Python engine uses `:9091`, not `:9090` — that port is already taken by the demo stack's Prometheus container.

---

## Proof table 1 — fault verification

Each fault type is verified against the live demo stack (`pytest tests/integration -v`, from `engine/`, with the demo stack up):

| Fault | Signature checked | Result |
|---|---|---|
| `net_latency` | `/rate` call latency rises > 200 ms | ✅ passed |
| `net_loss` | worst-of-N tail latency rises | ✅ passed |
| `cpu_pressure` | cgroup `throttled_periods > 0` under a tight cap | ✅ passed |
| `mem_pressure` | container memory limit reflects the injected cap | ✅ passed |
| `process_kill` | target exits non-zero; caller sees 502/504/connection error | ✅ passed |
| `dependency_fault` | dependency stops; caller returns HTTP 500 | ✅ passed |

**Result: 6/6 passing.**

## Proof table 2 — RCA loop accuracy

`blastwave-eval` injects each fault on the live demo stack (ground truth known), runs the RCA loop **blind**, and scores its verdict. Deterministic (heuristic) reasoner, 1 run per fault:

| Fault | Accuracy | Avg evidence hops |
|---|---|---|
| net_latency | 100% | 5.0 |
| net_loss | 0% | 5.0 |
| cpu_pressure | 100% | 3.0 |
| mem_pressure | 100% | 3.0 |
| process_kill | 100% | 2.0 |
| dependency_fault | 100% | 2.0 |
| **overall** | **83%** | — |

The single miss is `net_latency` vs `net_loss` — the hardest pair to separate from telemetry alone, since a uniform delay and a lossy tail can produce very similar latency curves; which of the two trips the classifier varies run to run with live network/cache timing. Numbers come only from the harness actually running; `EVAL_RUNS=N` for a larger sample.

## Live-verified example: a full drill session

Started the `seed-process_kill` drill through the running dashboard/API → an isolated `drill-<uuid>` sandbox booted (the live `ledger` stack was never touched) → the fault injected → a diagnosis submitted → scored:

```
correctness 50 · evidence 12.5 · speed 15 · method 10 · total 87.5 / 100
```

SM-2 rescheduled the `process_kill` category (reps 1, due +1 day); the sandbox was confirmed torn down afterward.

---

## Screenshots

### Overview
![Overview tab showing 4 stat tiles: open incidents, drills available, sessions this week, weakest fault category](docs/screenshots/overview.png)

### Incidents — live fault injection
![Incidents tab with a live-inject control and a table showing one resolved process_kill incident](docs/screenshots/incidents.png)

### Incident detail — a real RCA investigation
The RCA loop correctly diagnosed a live-injected `process_kill` fault at 0.90 confidence, with a two-step cited evidence chain and a generated postmortem:

![Incident detail showing root cause "the container process was killed", confidence 0.90, evidence chain, and postmortem](docs/screenshots/incident-detail.png)

### Progress — a real scored drill session
![Progress tab line chart showing one scored session at 87.5](docs/screenshots/progress.png)

### Faults — verification run log
![Faults tab showing the empty state, since no verification run has been recorded to this table yet](docs/screenshots/faults.png)

---

## Safety model (non-negotiable)

- **Blast radius is enforced in code.** Every fault `inject`/`clear` re-checks that its target belongs to the active project (`assert_in_project`); the drill runner can only ever touch `drill-<uuid>` projects, never a live stack.
- **Elevated capability is tightly scoped.** `tc/netem` runs in an ephemeral sidecar sharing the target's network namespace, with `NET_ADMIN` and nothing else (`cap_drop: ALL`, `no-new-privileges`, non-privileged); application containers never get elevated caps.
- **Sandboxes are fully torn down** (`down -v`); a reaper sweeps orphaned `drill-*` projects on startup.
- **The Docker socket is never mounted into a scenario/drill container.**
- **The RCA loop may not state a root cause it can't support with ≥2 real evidence items.**

---

## HTTP API

All routes except `/health` require `Authorization: Bearer <BLASTWAVE_OPERATOR_TOKEN>`, checked by the Node gateway.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | liveness |
| GET/POST | `/incidents` | list / create incidents |
| POST | `/incidents/inject` | **live plane**: inject a fault, open an incident |
| POST | `/incidents/:id/resolve` | clear the live fault, close the incident |
| POST | `/investigate` | run the RCA loop on an incident |
| GET | `/incidents/:id/investigation` | root cause + evidence chain + postmortem |
| GET/POST | `/drills` | list drills / compile a drill from an incident |
| GET/POST | `/sessions` | list / start a drill session (boots a sandbox) |
| POST | `/sessions/:id/submit` | submit a diagnosis, get a score + answer key |
| GET | `/analytics/overview` `/analytics/faults` | dashboard data |
| GET | `/analytics/export?dataset=…&format=csv` | flat CSV export |

---

## Tech stack

| Layer | Choice | Why |
|---|---|---|
| Engine | **Python 3.12**, FastAPI, `asyncio` | The Python showcase — async throughout, from the HTTP layer down to Docker control |
| Docker control | `aiodocker` | Async Docker Engine API client |
| HTTP client | `httpx` | Prometheus, Loki, and LLM provider calls |
| Database | **SQLite** via raw `aiosqlite` queries | Hand-written schema/migrations; no ORM — keeps SQL visible |
| Gateway | **Node.js 22**, Express 4 | The Node/Express showcase — real auth, CORS, routing, proxying |
| Gateway tests | Node's built-in `node:test` + `supertest` | No external test framework dependency |
| Demo app | **FastAPI (Python)** | The `ledger` demo service the drills fault-inject against |
| Observability | **Prometheus + Loki + Promtail + Grafana + cAdvisor** | Bundled in `demo/` — the RCA loop's senses |
| Dashboard | **React + Vite + plain JavaScript (JSX) + Recharts** | Plain JS by design — no build-time type layer; hand-written CSS, no utility framework |
| LLM | Any Messages-API-compatible provider (tool-use), via `httpx` | Fully config-driven (`BLASTWAVE_LLM_API_KEY`/`_API_URL`/`_MODEL`); deterministic heuristic fallback when unset |

---

## Layout

```
engine/             Python: fault engine, RCA loop, compiler, runner, eval, analytics, docker, internal FastAPI service
api/                 Node/Express: public HTTP gateway, auth, proxying to the Python engine
dashboard-js/        React + Vite + plain JS: 5 tabs, CSV export
demo/                "Ledger" FastAPI demo app + Postgres + Redis + rate-svc + observability stack (docker compose)
docs/screenshots/    Dashboard screenshots referenced above
```

Licensed under either of [Apache License, Version 2.0](LICENSE-APACHE) or [MIT license](LICENSE-MIT) at your option.
