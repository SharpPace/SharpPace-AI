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

## AI service commands

The AI service (FastAPI + LangGraph) lives in `ai/`. It uses its own virtual environment at `ai/.venv`. It has no database, so no Compose services are needed to test it.

### Run the AI tests

```
.\scripts\run-ai-tests.ps1
.\scripts\run-ai-tests.ps1 tests/unit -v
```

The script runs pytest with coverage from `ai/`. Coverage must stay at or above 80% (`fail_under` in `ai/pyproject.toml`).

### Run the AI server locally

The service needs `AI_*` settings. Copy them from `.env.example` into your local `.env`, and set `AI_INTERNAL_TOKEN` to a value of at least 16 characters. Do not commit real values. Then:

```
cd ai
.\.venv\Scripts\python.exe -m uvicorn src.main:create_app --factory --host 127.0.0.1 --port 8001
```

Liveness: `http://127.0.0.1:8001/health`. Readiness: `http://127.0.0.1:8001/health/ready`.

The AI service is not in `docker-compose.yml` yet. `ai/Dockerfile` exists but is not wired into Compose. Real Bedrock calls need the model ID and region confirmed first (open decision D-5).