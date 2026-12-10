# Night Watch

Night Watch is the Mission 01 API for Byte City's simulated banking nights. A risk desk publishes rules in English. The service compiles each publication once, orders events by sequence, and applies the resulting decisions to a durable ledger.

```mermaid
flowchart LR
    HTTP["FastAPI /decide"] --> Validate["Validate JSON"]
    Validate --> Queue["Order each banking night"]
    Queue --> Compile["Compile ruleset publications"]
    Queue --> Write["Open SQLite transaction"]
    Compile --> Write
    Write --> Rules["Evaluate rules against indexed history"]
    Rules --> Ledger["Apply balance, holds and freezes"]
    Ledger --> Commit["Commit ledger, event and response"]
    Commit --> Reply["Return the committed response"]
    Queue --> Replay["Replay an existing receipt"]
    Replay --> Reply
```

Python 3.12, FastAPI and Uvicorn serve the API. AsyncIO coordinates sessions. aiosqlite uses a background SQLite thread for WAL transactions with FULL synchronization. The ledger uses integer Taka and persists balances as decimal text so SQLite's signed 64-bit limit cannot change them. See the [architecture](docs/ARCHITECTURE.md) and [database design](docs/DATABASE_DESIGN.md).

## Run locally

Use Python 3.12. A fresh Windows checkout can create its environment with the launcher. Use `python3.12 -m venv .venv` and `.venv/bin/python` on macOS or Linux. The prepared Windows workspace already has `.venv`.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
```

Run the service from the repository root.

```powershell
$env:NIGHTWATCH_DB_PATH = 'data/nightwatch.db'
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8080 --workers 1
```

| Endpoint | Response |
| --- | --- |
| `GET /health` | HTTP 200 and `{"status":"ok"}` once SQLite is open |
| `POST /decide` | One JSON event in the official format. A valid decision returns 200. Contract errors use the specified 400, 409 or 422 JSON envelope. |

Use a fresh database or a fresh session ID for a new run. Reusing a committed sequence with the same event returns the cached status and body.

## Verify

```powershell
.\.venv\Scripts\python -m pytest --cov=app --cov-report=term-missing
.\.venv\Scripts\ruff check .
.\.venv\Scripts\python scripts/replay_night_zero.py '.\tests\fixtures\Night_Watch_Night_0.json' --base-url http://127.0.0.1:8080 --session-id practice-replay --strict-explanation
.\.venv\Scripts\python -m scripts.benchmark --base-url http://127.0.0.1:8080
```

The local fixture copy under `tests/fixtures` is ignored by Git. In a fresh checkout, extract it from the supplied ZIP and pass its path to the replay. The runner sends seq 4 before seq 3 in the concurrent wave and reports field-level differences. The test suite includes all event types, strict JSON errors, every official operator and historical window, Unicode, sequence gaps, competing duplicates, ledger invariants with Hypothesis, and real Uvicorn process kills on either side of a write commit. See the [verification report](docs/VERIFICATION.md) for the measured results.

## Rules and recovery

The compiler protects quoted values, parses the desk's grouping and outcome language, and maps predicates to a typed condition tree. The runtime computes referenced facts from indexed committed history and evaluates the typed tree deterministically. The live ruleset can read events from before its publication. A failed start uses that ruleset's default and a failed update leaves the previous publication active.

The supported grammar covers the tested wording and official keyword table. Novel wording can produce a 422 or map differently from the risk desk's intent. The service has no runtime model integration. The grader's hidden nights and the inferred decisions for competing rule matches and multiple gaps are described in [specification decisions](docs/ASSUMPTIONS.md).

An acknowledged receipt can be replayed after a restart. An interrupted transaction rolls back. Outstanding deliveries in memory need to be sent again after a process kill. Run exactly one worker against a given database.

## Packaging and deployment

Railway uses `railway.json` and `Dockerfile.railway` to serve public HTTPS with one Uvicorn worker and a persistent SQLite volume mounted at `/data`. The startup script assigns the mount to the `nightwatch` user and drops privileges before launching the API. `Dockerfile` and `fly.toml` provide the Fly.io configuration. See the [deployment runbook](docs/DEPLOYMENT_PLAN.md) and the [video walkthrough script](docs/EXPLANATION_VIDEO.md).

## Credits

- RUET CSE Fest organizers provided the Night Watch problem, rule language and Night 0 practice fixture.
- OpenAI Codex assisted with architecture, implementation, review, and verification. The running service uses a deterministic compiler.
- FastAPI, Starlette, Uvicorn, Pydantic, AnyIO and aiosqlite support the service. Python's standard library and SQLite support parsing, integer arithmetic, time, and persistence. Pytest, HTTPX, Hypothesis, Coverage.py and Ruff support testing and review. The two requirements files credit and pin the complete dependency set.
