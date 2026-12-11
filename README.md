# SharpPace AI Technologies
Product: SharpPace AI Business Operations Agent Platform
Product direction: Intelligent agents. Smarter business operations.
Initial market: SMEs across multiple industries
MVP focus: Customer support and enquiry handling

---

## Backend development commands

The Django project root is `backend/app/`. The shared virtual environment is `.venv` at the repo root (Python 3.12).

### Run the stack with Docker Compose

Add this line to your local `.env` once (Compose reads it to start the `django` service by default):

```
COMPOSE_PROFILES=app
```

Then:

```
docker compose up -d
```

The API is at `http://127.0.0.1:8000/`. Liveness: `http://127.0.0.1:8000/health/`. Readiness: `http://127.0.0.1:8000/health/db/`. Postgres is on host port 5433, Redis on 6379.

Stop everything with `docker compose down`.

### Run the server locally (without the django container)

Start the database first with `docker compose up -d postgres`. Settings read environment variables and do not load `.env` automatically, so set them in the shell first (PowerShell):

```
.\.venv\Scripts\Activate.ps1
cd backend\app
$env:DJANGO_SETTINGS_MODULE = "app_settings.settings.dev"
$env:DJANGO_SECRET_KEY = "<dev secret>"
$env:POSTGRES_HOST = "127.0.0.1"
$env:POSTGRES_PORT = "5433"
python manage.py runserver
```

Set `POSTGRES_PASSWORD` and any other `POSTGRES_*` values to match your `.env`. Do not commit real values.

### Run the tests

`POSTGRES_PASSWORD` is required (no default). Settings do not load `.env` automatically. On Windows, prefer the host-side helper (loads repo-root `.env`, points at Compose Postgres on `127.0.0.1:5433`, runs with coverage):

```
.\scripts\run-backend-tests.ps1
.\scripts\run-backend-tests.ps1 core/tests/test_database_foundation.py -v
```

Or from `backend/app/` after exporting the same variables into the shell:

```
python -m pytest
python -m pytest core/tests/test_project_bootstrap.py -v
python -m pytest --cov
```

Inside the container: `docker compose --profile app run --rm django python -m pytest`. Coverage must stay at or above 80% (`fail_under` in `backend/app/pyproject.toml`).

### Lint and format

From `backend/app/`:

```
ruff check .
ruff format --check .
ruff format .
```

The last command applies formatting. The first two only report.

### Migrations

Do not run `makemigrations` in the shared branch without approval. Migrations are proposed in Markdown first (`CLAUDE.md` §4, step 10). Django's built-in migrations apply on first use of the database.

## Agent services commands

SharpPace runs as a small multi-agent platform. Django calls the **platform planner**, which delegates to specialist agents. Each project has its own tests and, for the agents, its own virtual environment.

| Project | Path | Role |
|---|---|---|
| Agent contracts | `packages/agent-contracts` | Versioned schemas, HMAC signing and replay helpers shared by the services |
| Platform planner | `agents/platform-planner` | Stateless FastAPI service: routes a request to an enabled agent. No database |
| Customer support agent | `agents/customer-support-agent` | FastAPI + LangGraph agent: knowledge retrieval, grounded answers, ingestion worker |

The support agent uses its own virtual environment at `agents/customer-support-agent/.venv`. It needs no Compose services for its unit tests.

### Run the agent tests

```
.\scripts\run-agent-tests.ps1                         # all three projects
.\scripts\run-agent-tests.ps1 -Project customer-support-agent tests/unit -v
```

Each project enforces its own coverage floor in its `pyproject.toml` (`fail_under`).

### Run the services locally

Copy the settings from `.env.example` into your local `.env`. Set `AI_INTERNAL_TOKEN`, `DJANGO_TO_PLANNER_KEY` and `PLANNER_TO_AGENT_KEY` to three different values (the two hop keys must be at least 32 bytes). Do not commit real values. With Compose:

```
docker compose --profile app up -d platform-planner customer-support-agent
```

Planner liveness: `http://127.0.0.1:8002/health`. Support agent liveness: `http://127.0.0.1:8001/health`; readiness: `http://127.0.0.1:8001/health/ready`. Both ports are bound to loopback only. Django's knowledge admin routes (domain check, purge, refresh) call the support agent directly; this is the one documented exception to "Django calls only the planner". Real Bedrock calls need the model ID and region confirmed first (open decision D-5).