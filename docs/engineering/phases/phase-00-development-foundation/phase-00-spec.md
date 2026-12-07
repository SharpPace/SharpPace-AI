# Phase 0 Specification — Development Foundation

**Phase:** 0 — Development foundation
**Tasks:** 0.01 (structure), 0.02 (conventions), 0.03 (backend environment), 0.04 (test infrastructure), 0.05 (local development), 0.06 (architecture review)
**Status:** 0.01–0.06 approved by project owner (Parts A–F). Phase 0 acceptance is not yet complete; see Part F follow-ups. Task status is tracked only in `docs/engineering/task-status.md`.

This is the single specification file for Phase 0. Each section below corresponds to one task.

---

## Part A — Repository structure (Task 0.01)


#### Top level

```
SharpPace-AI/
├── backend/                      # Django + DRF core service
├── ai/                           # FastAPI + LangGraph agent service
├── frontend/                     # React + Vite + JSX + MUI
├── infrastructure/
│   ├── docker/                   # Dockerfiles per service
│   └── terraform/
│       ├── modules/              # shared modules
│       ├── aws/{dev,test,prod}/
│       └── gcp/{dev,test,prod}/
├── scripts/                      # dev and CI helper scripts
├── docs/
│   ├── product/PRD.md
│   └── engineering/
│       ├── Master-Development-Roadmap.md
│       ├── phase-00-spec.md (Part A)
│       ├── architecture/architecture-diagram.png
│       ├── architecture/deployment-diagram.png
│       ├── architecture/customer-journey-diagram.png
│       └── phases/phase-NN-*/PHASE-NN.md   # roadmap copied per phase
├── docker-compose.yml            # Task 0.05
├── .env.example                  # variable names only, no values (Task 0.02)
├── .gitignore                    # .env and .idea/ ignored
├── CLAUDE.md
└── README.md
```

#### Backend (Django + DRF) — Amos DRF layout

Project root is `backend/app/`. Settings package name follows the Amos variant chosen later (`app` for Token auth, `app_settings` for JWT with the `ok/message/results` envelope). Auth and envelope are open decisions (CLAUDE.md section 3), so the settings package name is not final.

```
backend/
├── app/
│   ├── manage.py
│   ├── app_settings/             # settings package: settings, urls, wsgi/asgi, celery app
│   ├── core/                     # shared BaseModel, shared permissions and helpers
│   ├── {feature}/                # one Django app per feature, added in its phase
│   │   ├── models.py
│   │   ├── views.py
│   │   ├── urls.py
│   │   ├── serializers.py
│   │   ├── permissions.py
│   │   ├── services.py           # all business logic
│   │   ├── tasks.py              # Celery, only when async work is needed
│   │   ├── signals.py            # only when rows must be created after a save
│   │   ├── management/commands/
│   │   └── tests/                # package, one module per concern
│   └── requirements/             # base.txt, dev.txt, test.txt (pinned, Task 0.03)
└── .flake8
```

Rules carried from the pack: fat serializers, thin views, one `services.py` with `run()`, tests for every model, serializer, view, service, and task (happy path, failure, security). Each feature mounts under `api/v1/{feature}/`.

#### AI service (FastAPI + LangGraph) — Amos FastAPI layout

```
ai/
├── src/
│   ├── modules/                  # one folder per feature (vertical slice)
│   │   ├── agent/                # LangGraph graphs and nodes
│   │   ├── retrieval/            # RAG, Phase 7
│   │   ├── tools/                # read-only tool gateway, Phase 8
│   │   └── escalation/           # human handoff, Phase 9
│   │       # each module: routes.py, schemas.py, models.py, service.py,
│   │       # crud.py (only if queries repeat), dependencies.py,
│   │       # permissions.py, exceptions.py, constants.py, enums.py
│   ├── modules/common/           # pagination, shared schemas, exceptions, utils
│   ├── infrastructure/           # config, database, auth, cache, logging, middleware
│   ├── interfaces/api/v1/        # router mounting, main.py
│   └── wiring/                   # how modules plug into the app
├── migrations/                   # Alembic, one versions/ folder
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── fixtures/
│   └── conftest.py
└── requirements/
```

Rules carried from the pack: routes stay thin and never contain query code. Services own the logic. Exceptions are domain classes translated to HTTP in one place. Routes mount under `/api/v1/{feature}/`. Avoid extra layers until there is a clear benefit.

#### Frontend (React + Vite + JSX + MUI) — Amos Frontend layout

```
frontend/
├── src/
│   ├── main.jsx                  # providers only
│   ├── App.jsx                   # providers only
│   ├── router.jsx                # all routes registered here
│   ├── assets/
│   │   ├── theme/                # light and dark theme tokens
│   │   └── images/, fonts/
│   ├── components/               # Custom* primitives, one folder each
│   ├── examples/                 # composites: cards, tables, forms, charts
│   ├── layouts/                  # page layouts, navbars, sidenav
│   ├── pages/{page}/
│   │   ├── index.jsx             # thin: composes components and hooks
│   │   ├── components/           # components used only by this page
│   │   └── data/
│   ├── store/                    # context providers and hooks/
│   └── utils/
│       ├── apis.js               # API call functions
│       ├── helpers/              # http.js, auth.js, funcs.js
│       └── schema/               # form validation schemas
└── tests/                        # written only when asked
```

Rules carried from the pack: server state goes through the data-fetching layer, never `useEffect` fetching. Every mutation invalidates the affected query keys on success. Colours, spacing, and font sizes come from the theme, never hardcoded. Forms are schema-driven. Modals use one shared modal component.

**Dependency note:** the Amos frontend uses TanStack Query, TanStack Form with zod, React Router 7, and MUI X DataGrid. The approved stack lists only React, Vite, JSX, and MUI. Each of these needs owner approval before it is added (CLAUDE.md section 9).

#### Folder creation rule

Folders are created by the phase that first needs them. Empty folders are not committed. The existing `backend/`, `ai/`, `frontend/`, `infrastructure/`, and `scripts/` folders stay as they are until then.

---

## Part B — Repository conventions (Task 0.02)

### Repository Conventions


These rules apply to the whole monorepo. The structure they refer to is in `phase-00-spec.md (Part A)`. Where a tool named here has a pinned version, that version comes from Task 0.03.

#### 1. Naming

| Item | Convention | Example |
|---|---|---|
| Python modules, functions, variables | `snake_case` | `services.py`, `create_agent()` |
| Python classes | `PascalCase` | `AgentService` |
| Django apps (features) | singular or short plural `snake_case` folder under `backend/app/` | `backend/app/agents/` |
| FastAPI modules | `snake_case` folder under `ai/src/modules/` | `ai/src/modules/retrieval/` |
| React components | `PascalCase.jsx`, one component per file | `CustomDataTable.jsx` |
| React hooks | `useCamelCase.js` | `useAgentList.js` |
| Other JS modules | `camelCase.js` | `apis.js`, `http.js` |
| Folders (frontend) | `camelCase` for code folders; `kebab-case` only for phase folders | `examples/`, `phase-01-django-project-foundation/` |
| Markdown docs | `kebab-case.md`, except the existing roadmap and PRD names, which stay as they are | `phase-00-spec.md (Part A)` |
| Migrations | Django and Alembic defaults; the message says what changes | `0003_agent_status.py` |

Do not add a suffix to a file to avoid checking for an existing one. Section 10 covers this.

#### 2. Python formatting, linting, and coverage

- **Tool:** Ruff for formatting and linting. It replaces Black, isort, and Flake8 with one tool and one config. Its cache (`.ruff_cache/`) is ignored in `.gitignore`.
- **Coverage:** coverage.py, run through pytest-cov. Coverage is measured on every service's test run. The minimum threshold is set in Task 0.04 and is not fixed here.
- **Line length:** 88. **Quotes:** double.
- **Config location:** one `pyproject.toml` per Python service (`backend/app/`, `ai/`), with a `[tool.ruff]` section and coverage settings. Repo-root configuration is not used for Python.
- **Lint rules:** Ruff default set, plus `I` (import sorting), `B` (bugbear), `S` (bandit security) for `ai/` and `backend/`, and `DJ` (Django) for `backend/` only. A rule is only ignored with an inline `# noqa: <code>` comment that gives the reason.
- **Type hints:** required on public service functions and on FastAPI route signatures. Not required in tests.
- **Commands:** `ruff format --check`, `ruff check`, and the coverage run must all pass before a change is committed. The exact commands go in CLAUDE.md section 10 once the code exists.

#### 3. JavaScript and JSX formatting

- **Tool:** Prettier for formatting, ESLint for linting (flat config, React and React Hooks plugins).
- **Language:** `.js` and `.jsx` only. TypeScript is prohibited (CLAUDE.md section 2), so no `.ts` or `.tsx` files and no TypeScript ESLint parser.
- **Style:** single quotes, semicolons, 2-space indent, trailing commas, print width 100.
- **Config location:** one Prettier config and one ESLint config in `frontend/`.
- **Component files:** one exported component per file. The file name matches the component name.

#### 4. Import conventions

**Python**

- Sorted by Ruff (`I`): standard library, third-party, then first-party.
- First-party imports are absolute from the service root (`app.agents.services`, `src.modules.agent.service`). No relative imports across features.
- Relative imports are allowed only inside one feature folder (for example `from .models import Agent`).
- No wildcard imports (`from x import *`).
- Business logic is imported from `services.py`, never from `views.py` into another feature's `models.py`.

**JavaScript**

- Order: React and third-party packages, then MUI, then project modules, then styles and assets.
- Project imports use the `@/` alias, which points to `frontend/src/`. The alias is defined once in the Vite config and in the ESLint import resolver. Relative imports are allowed only within the same folder.
- Named exports only, for components, hooks, and helpers. No default exports.

#### 5. Environment-variable naming

- **Format:** `SCREAMING_SNAKE_CASE`.
- **Prefix by owner:** `DJANGO_` for backend settings, `AI_` for the FastAPI service, `FRONTEND_` is not used. Vite exposes only variables starting with `VITE_`, and only non-secret values may use that prefix.
- **Shared infrastructure:** `POSTGRES_*`, `REDIS_*`, `CELERY_*`, `AWS_*`, `GCP_*` without a service prefix.
- **Booleans:** `true` or `false` in lowercase.
- **Secrets:** no secret value is ever written in code, in `docker-compose.yml`, or in `.env.example`. `.env.example` lists the names with empty or placeholder values (`changeme` is not allowed; use an empty value or a comment). Secrets are read from the environment in production, from the secrets manager (CLAUDE.md section 6).
- **Documentation:** every new variable is added to `.env.example` in the same change as the code that reads it, with a one-line comment.

#### 6. Documentation conventions

- **Location:** product and engineering docs live under `docs/`. Code-level docs go in the module folder only when they are needed to use that module.
- **Traceability:** every design or code change names its phase and task (for example "Phase 1, Task 1.01") in the commit message or the PR description.
- **Status:** task status changes only in `docs/engineering/task-status.md` (CLAUDE.md section 9).
- **Task proposal flow:** a task's proposal is written in its own kebab-case file in `docs/engineering/proposals/`, next to `task-status.md` (for example `test-infrastructure.md` for Task 0.04). The owner reviews that file. On approval, its content is merged into the phase spec as a new Part, the proposal file is deleted, and `task-status.md` moves the task to Completed in the same change. Nothing is merged into the phase spec before approval.
- **Headers:** every document starts with a title and a status line (`**Status:** ...`).
- **Diagrams:** Mermaid in the source file where practical. PNG exports sit in `docs/engineering/architecture/`.
- **Language:** English, UK spelling (the roadmap uses "organisation" and "authorises").
- **No duplicates:** a fact lives in one document. Others link to it.

#### 7. Branch and commit conventions

- **Base branch:** `main`. Nothing is committed to `main` directly (CLAUDE.md section 9).
- **Branch names:** `<type>/phase-<NN>-<short-slug>`, for example `feat/phase-01-django-bootstrap`. Types: `feat`, `fix`, `docs`, `chore`, `test`, `refactor`.
- **Commit messages:** Conventional Commits. `type(scope): summary` in the imperative mood, at most 72 characters. The scope is the service or area: `backend`, `ai`, `frontend`, `infra`, `docs`, `repo`.
- **Body:** explains why. Lists the task ID (`Refs: Task 1.01`).
- **Granularity:** one task per branch where practical. A task's tests and its approved implementation can be separate commits.
- **Commits and pushes happen only when the owner asks** (CLAUDE.md section 9).
- **Attribution lines** follow the rule set by the session at the time of commit.

#### 8. Test naming conventions

- **Tools:** pytest for Django and FastAPI. Frontend test tooling is decided in Task 0.04 and not here.
- **Files:** `test_<unit>.py`, under a `tests/` package in each feature (`backend/app/{feature}/tests/`) or under `ai/tests/unit/` and `ai/tests/integration/`.
- **Functions:** `test_<behaviour>_<condition>_<expected>`. Example: `test_list_agents_other_tenant_returns_404`.
- **Classes:** optional. When used, `Test<Unit>` groups behaviours of one unit.
- **Required categories** in names or markers: `happy`, `failure`, `security`. Security tests cover cross-tenant access, role denial, and forged IDs (roadmap section 16).
- **No test depends on another test's order or on a production service.**

#### 9. Application module organisation

Follows `phase-00-spec.md (Part A)` and the Amos pack for each framework.

- **Django:** each feature is a flat app under `backend/app/`. Required files: `models.py`, `views.py`, `urls.py`, `serializers.py`, `permissions.py`, `services.py`, and a `tests/` package. `tasks.py`, `signals.py`, and `management/commands/` are added only when needed.
- **FastAPI:** each feature is a vertical slice under `ai/src/modules/`. Files: `routes.py`, `schemas.py`, `service.py`, and only when needed `models.py`, `crud.py`, `dependencies.py`, `permissions.py`, `exceptions.py`, `constants.py`, `enums.py`.
- **React:** `pages/{page}/index.jsx` is thin. Shared components go in `components/` or `examples/`. Page-only components go in `pages/{page}/components/`.
- **Logic placement:** Django business logic is in `services.py`. Serializers and views contain no business logic. FastAPI route handlers contain no query code.
- **New top-level folders** need a plan first (CLAUDE.md section 5a).

#### 10. Reuse before creating

Before adding a file, function, component, serializer, view, or hook, search for an existing one (CLAUDE.md section 5a). This is a review rule, not a naming rule. It applies to every task.

#### 11. Git hygiene

- `.env` is never committed. `.env.example` is committed.
- `.idea/` and other IDE folders are ignored.
- Generated files (`__pycache__/`, `node_modules/`, `dist/`, build outputs, coverage) are ignored.
- Migrations are committed with their feature, not separately.

#### 12. Decisions (approved)

1. **Python tooling:** Ruff for formatting and linting, coverage.py for coverage.
2. **Frontend tooling:** Prettier and ESLint, JSX only, no TypeScript.
3. **Component exports:** named exports only.
4. **Branch prefix:** `feat/phase-NN-slug`, `fix/`, `docs/`, `chore/`, `test/`, `refactor/`.
5. **Frontend `@/` alias** for `frontend/src/`, defined once in the Vite and ESLint configs.

#### Acceptance check for Task 0.02

- [x] Every item in the roadmap list has a rule above.
- [x] Open points in section 12 are answered by the owner.
- [ ] Tool versions are set in Task 0.03 (carried into Task 0.03).

---

## Part C — Backend environment (Task 0.03)

### Backend Environment Specification


This document is the single source for backend tool versions. Other documents link here; they do not repeat version numbers. Dependency files (`backend/app/requirements/`, `ai/requirements/`) are created in Phase 1 and must match this table.

#### 1. Versions

| Component | Candidate version | Support status (as found) | Compatibility notes | Verified |
|---|---|---|---|---|
| Python | 3.12 (latest 3.12.x patch) | Stable | Django 5.2 supports 3.10–3.14 (Context7, Django FAQ). Celery 5.7 and DRF current releases support 3.10+. Chosen over 3.13 for the widest library support. | Verified against Context7 docs |
| Django | **5.2.20** (LTS) | LTS, mainstream support ended Dec 2025, extended support to Apr 2028 | Django 6.0 requires Python 3.12+ and is a feature release. Django 6.2 LTS is expected Apr 2027; upgrade then, not now. | Confirmed on PyPI |
| Django REST Framework | **3.18.3** | Requires Python 3.10+ and `django>=5.2` (PyPI metadata) | Compatible with Django 5.2 LTS. Default permission class is `AllowAny`, so the project must set `DEFAULT_PERMISSION_CLASSES` explicitly (Tasks 2.01 and 3.x). | Confirmed on PyPI |
| drf-spectacular | **0.30.0** | Actively maintained | Use `drf-spectacular-sidecar` (**2026.10.1**) to serve Swagger UI assets pinned and self-hosted, instead of the default `@latest` CDN. | Confirmed on PyPI |
| FastAPI | **0.165.0** | Requires Python 3.11+ (compatible with 3.12) | Uses Pydantic v2. | Confirmed on PyPI |
| Pydantic | v2 (version resolved by FastAPI) | Current major | Required by FastAPI in the AI service. | Pending |
| LangGraph | Set in Phase 6 (Task 6.01) | — | Not needed for Phase 0; the AI service dependency is pinned when Phase 6 starts. | Deferred |
| PostgreSQL | 18.x (17.x acceptable fallback) | 18 is the current GA major; 19 is in beta | Use the latest 18 minor. PostgreSQL 14 reaches end of life 12 Nov 2026 and must not be used. pgvector version is set in Task 7.05 with the embedding decision. | Pending (confirm latest 18 minor) |
| Redis | 8.x (latest 8.x patch) | 8.10 line reported; patch numbers unconfirmed | Redis server version for local and cloud. Client is `redis-py`, version pinned at Phase 1. | Pending |
| Celery | **5.7.0** | PyPI latest. Requires `kombu>=5.7.0` | Conditional: applies only if ingestion runs on Celery (open decision, CLAUDE.md section 3). Redis client for Celery's broker: redis-py ≥ 6.4.0 (Context7 5.7 notes); the project pins redis-py **8.2.0**. Redis server minimum 6.2.0. If Lambda + SQS is chosen, Celery is removed. | Confirmed on PyPI |
| redis-py (client) | **8.2.0** | PyPI latest | Client for Redis. | Confirmed on PyPI |
| Ruff | **0.17.6** | PyPI latest. Requires Python ≥3.7 | Linting and formatting per phase-00-spec.md (Part B) section 2. | Confirmed on PyPI |
| coverage.py via pytest-cov | **pytest-cov 7.1.0** | PyPI latest | Threshold set in Task 0.04. | Confirmed on PyPI |
| pytest-django | **4.14.0** | PyPI latest | Django test integration. | Confirmed on PyPI |
| factory-boy | **3.3.3** | PyPI latest | Test factories (Task 0.04). | Confirmed on PyPI |
| httpx | **0.29.0** | PyPI latest | FastAPI test client. | Confirmed on PyPI |
| Docker and Docker Compose | Set in Task 0.05 | — | Local services only. | Deferred |

Pinning rule: every dependency in the requirements files uses an exact version (`==`). Upper bounds are not used for the framework packages.

#### 2. Testing dependencies

| Package | Purpose | Used by |
|---|---|---|
| pytest | Test runner | backend, ai |
| pytest-django | Django test integration | backend |
| pytest-cov | Coverage through coverage.py | backend, ai |
| factory-boy | Test factories (Task 0.04) | backend |
| httpx | FastAPI test client | ai |

Mocking uses `unittest.mock` from the standard library. No other mocking library is added without approval.

#### 3. Environment variables

Names only. Values live in `.env` (never committed) and the secrets manager in production (CLAUDE.md section 6). Each name is added to `.env.example` in the change that first reads it, with a one-line comment (phase-00-spec.md (Part B) section 5).

| Variable | Owner | Secret | Purpose |
|---|---|---|---|
| `DJANGO_SECRET_KEY` | backend | yes | Django signing key |
| `DJANGO_DEBUG` | backend | no | `true` or `false` |
| `DJANGO_ALLOWED_HOSTS` | backend | no | Comma-separated host list |
| `DJANGO_SETTINGS_MODULE` | backend | no | Settings package path |
| `AI_SERVICE_URL` | backend | no | Base URL of the FastAPI service |
| `AI_INTERNAL_TOKEN` | shared | yes | Service-to-service auth (method set in Task 2.01) |
| `AI_DEBUG` | ai | no | `true` or `false` |
| `POSTGRES_HOST` | shared | no | Database host |
| `POSTGRES_PORT` | shared | no | Database port |
| `POSTGRES_DB` | shared | no | Database name |
| `POSTGRES_USER` | shared | no | Database user |
| `POSTGRES_PASSWORD` | shared | yes | Database password |
| `REDIS_URL` | shared | no | Redis connection URL, without credentials in the value when possible |
| `CELERY_BROKER_URL` | shared | yes | Only if Celery is chosen |

`VITE_*` variables are frontend-only and non-secret; none are defined in this document.

#### 4. Local development services

| Service | Image or source | Port (host) | Started by |
|---|---|---|---|
| PostgreSQL 18 with pgvector | Official Postgres image plus pgvector | 5432 | `docker-compose.yml` (Task 0.05) |
| Redis 8 | Official Redis image | 6379 | `docker-compose.yml` (Task 0.05) |
| Django dev server | Host Python venv | 8000 | Manual |
| FastAPI dev server | Host Python venv | 8001 | Manual |
| Celery worker | Host Python venv, only if Celery is chosen | — | Manual |

Services run in containers. Application code runs in host virtual environments (`.venv`, ignored by git) until Task 0.05 decides otherwise.

#### 5. API documentation (Swagger)

- **Django:** `drf-spectacular` generates the OpenAPI 3 schema. Swagger UI at `/api/v1/schema/swagger-ui/`, schema at `/api/v1/schema/` (url-structure decision U4).
- **FastAPI:** built-in OpenAPI. Swagger UI at `/docs`, schema at `/openapi.json`.
- **Environments:** enabled in development and test. In production, disabled for now. Protection (authenticated staff only) is applied later, before any production release.
- **Production hardening (required before release):**
  - Django: set `SERVE_PERMISSIONS` to `IsAdminUser` (drf-spectacular default is `AllowAny`) and set `SERVE_INCLUDE_SCHEMA` to `False` in production. Serve Swagger assets from `drf-spectacular-sidecar` with a pinned version, not the default `@latest` CDN.
  - FastAPI: set `docs_url=None`, `redoc_url=None` and `openapi_url=None` when `AI_DEBUG` is `false`, or put the docs routes behind the internal auth dependency.
- **Status:** owner decision recorded. The `drf-spectacular` and `drf-spectacular-sidecar` pins are added to the Task 0.03 table once confirmed.

#### 6. Open items before approval

1. PostgreSQL 18 and Redis 8 server patch numbers are not yet confirmed on postgresql.org and redis.io. Confirm before the Task 0.05 Docker images are pinned.
2. Decide Celery or Lambda + SQS for ingestion (CLAUDE.md section 3). Celery is provisional until then.

#### Acceptance check for Task 0.03

- [x] Every component in the roadmap list has a version or a stated deferral.
- [x] Python, Django, DRF, and Celery compatibility is recorded (Context7 and PyPI metadata).
- [x] Owner approves the versions.
- [ ] PostgreSQL and Redis server patch numbers confirmed (carried into Task 0.05).

---

## Part D — Test infrastructure (Task 0.04)

**Status:** Approved by project owner. Sources: Master Roadmap Task 0.04; Parts A–C; Amos DRF and Amos FastAPI testing packs (patterns only).

Configuration is written here. Files are created in Phase 1 (backend) and Phase 6 (AI service).

#### 1. Test runner and configuration

Each service keeps its test configuration in its own `pyproject.toml`, under `[tool.pytest.ini_options]`. No separate `pytest.ini`, so there is one config file per service (phase-00-spec.md, Part B section 2).

Backend (`backend/app/pyproject.toml`), proposed:

```toml
[tool.pytest.ini_options]
DJANGO_SETTINGS_MODULE = "app_settings.settings.test"
python_files = ["test_*.py"]
testpaths = ["core"]  # add each feature app here when its phase starts
addopts = "--reuse-db --strict-markers -ra"
filterwarnings = ["error"]
markers = [
    "unit: fast tests with no database and no network",
    "integration: tests that need the Compose services (PostgreSQL, Redis)",
    "security: authentication, permission, tenant-isolation and forged-ID cases",
    "slow: tests that take more than about 2 seconds",
]

[tool.coverage.run]
source = ["."]
branch = true
omit = ["*/migrations/*", "*/tests/*", "manage.py"]

[tool.coverage.report]
fail_under = 80
show_missing = true
```

AI service (`ai/pyproject.toml`), proposed:

```toml
[tool.pytest.ini_options]
python_files = ["test_*.py"]
testpaths = ["tests"]
addopts = "--strict-markers -ra"
filterwarnings = ["error"]
asyncio_mode = "auto"
markers = [
    "unit: fast tests with no network",
    "integration: tests that need the Compose services",
    "security: authentication, permission, tenant-isolation and forged-ID cases",
    "slow: tests that take more than about 2 seconds",
]

[tool.coverage.run]
source = ["src"]
branch = true

[tool.coverage.report]
fail_under = 80
show_missing = true
```

`asyncio_mode = "auto"` depends on the `pytest-asyncio` decision (section 3). Remove the line if that package is not approved.

Rules:

- `filterwarnings = ["error"]` makes warnings fail the build. A third-party warning that cannot be fixed is added to the config by name, with a reason, not silenced globally.
- `--strict-markers` with the `markers` list stops unregistered markers from passing silently.
- Coverage uses branch coverage. The 80% threshold is a starting gate. It is raised when a phase closes, never lowered to pass a build.
- The threshold applies to the whole service. Critical modules (tenancy, permissions, auth, escalation) are reviewed in the test plan even when the total is above 80%.

#### 2. Django test configuration

- Test settings live in `backend/config/settings/test.py`. It imports the base settings and overrides only what tests need: `DEBUG = False` (set explicitly, not left to the environment), fast password hasher, in-memory email backend, Celery in eager mode if Celery is chosen, and no external network. Test settings never hold secrets.
- `DJANGO_SETTINGS_MODULE` is set in `pyproject.toml`, so `pytest` needs no environment variable to start.
- Tests use `pytest-django`. Database access is marked with `@pytest.mark.django_db` or the `db` fixture. Unmarked tests cannot touch the database.
- The runner is `pytest` for Django and FastAPI, as set in phase-00-spec.md Part B. Amos's DRF pack uses Django's `manage.py test`. This is a deliberate deviation from the Amos pack. 

#### 3. FastAPI test configuration

- Tests use `httpx.AsyncClient` with `httpx.ASGITransport(app=app)` for in-process requests. `TestClient` is not used, so there is one HTTP client for all AI-service tests. This matches the Amos FastAPI pack.
- Async tests need `pytest-asyncio`. It is not in the Part C list, so adding it needs owner approval. The Amos FastAPI pack uses it in `asyncio_mode = "auto"`. 
- App settings for tests are supplied with a `Settings` override fixture, not by editing environment variables in code.

#### 4. Test database strategy

- **Real PostgreSQL 18 for backend tests.** SQLite is not used. Tenant isolation, JSON fields, constraints and (later) pgvector behave differently on SQLite, so SQLite results would not prove the production behaviour.
- The test database comes from the Compose PostgreSQL service (Task 0.05). Django creates `test_<POSTGRES_DB>` automatically.
- `--reuse-db` keeps the test database between local runs for speed. `--create-db` forces a rebuild after a migration change. CI always runs with `--create-db`.
- Each test runs in a transaction that is rolled back (pytest-django default). Tests that check transaction behaviour, including `on_commit` callbacks, use `@pytest.mark.django_db(transaction=True)`.
- Migrations run in tests, so a broken migration fails the suite. `--nomigrations` is not used.
- The AI service has no database of its own. It uses fakes for the Django-signed context and the internal API (section 7).

#### 4a. `TestDb` helper

pytest-django already provides the database lifecycle: `django_db_setup` (session fixture, overridable in `conftest.py`), the `db` and `transactional_db` fixtures, `django_db_reset_sequences`, and the `--reuse-db` / `--create-db` options. `TestDb` therefore does not replace these. It adds only the guards and the helpers the project needs, in one place:

```python
# backend/app/common/tests/db.py (created in Phase 1)
class TestDb:
    """Guards and helpers for the Postgres test database. Not a second test runner."""

    __test__ = False  # stop pytest collecting this class as a test case

    REQUIRED_VENDOR = "postgresql"
    REQUIRED_MAJOR_VERSION = 18
    TEST_NAME_PREFIX = "test_"

    @classmethod
    def assert_safe(cls, connection):
        # Refuse to run tests unless the connection is Postgres and points at a test_ database.
        if connection.vendor != cls.REQUIRED_VENDOR:
            raise RuntimeError("Tests require PostgreSQL 18 (no SQLite).")
        if not connection.settings_dict["NAME"].startswith(cls.TEST_NAME_PREFIX):
            raise RuntimeError("Refusing to run tests against a non-test database.")

    @staticmethod
    def server_major_version(connection):
        # psycopg 3 reports server_version as an integer, for example 180002 for 18.2.
        return connection.connection.info.server_version // 10000

    @classmethod
    def assert_server_version(cls, connection):
        major = cls.server_major_version(connection)
        if major != cls.REQUIRED_MAJOR_VERSION:
            raise RuntimeError(
                f"Tests require PostgreSQL {cls.REQUIRED_MAJOR_VERSION}, found {major}."
            )
```

Use:

- `backend/conftest.py` overrides `django_db_setup`, calls `TestDb.assert_safe` and `TestDb.assert_server_version` after pytest-django builds the database, and fails the session if either check fails.
- No test calls `TestDb` directly. Tests use `db`, `transactional_db`, and the shared fixtures in section 5.
- The guard runs once per session, so the cost is negligible.
- The code assumes psycopg 3 (`connection.connection.info`). The phase spec pins the driver; if it pins psycopg 2, this helper changes.

Why this shape: the official hook is `django_db_setup`, so the class sits on that hook rather than reimplementing database creation. Reimplementing creation would drift from pytest-django's behaviour on every upgrade.


#### 5. Fixtures

- `backend/conftest.py` holds fixtures shared by all apps: API client (`api_client`), authenticated client factory (`auth_client_for(user)`), and the tenant context helper. Fixtures are not duplicated in app test folders (phase-00-spec.md, Part A, and CLAUDE.md section 5a).
- Each app keeps only fixtures specific to it in `app/<feature>/tests/conftest.py`.
- `ai/tests/conftest.py` holds the settings override, the in-process async client, and the fake internal-service token fixture.
- Fixture names state what they return: `tenant_a`, `user_in_tenant_a`, `user_in_tenant_b`. Two-tenant fixtures are the default for any tenant-scoped test (section 8).
- Fixtures are function-scoped unless creating them is expensive. Session-scoped fixtures must not write to the database.
- Public and private API tests are split into separate classes: unauthenticated tests (expect 401) and authenticated tests (client forced or token-based, per test). This follows the Amos pattern.
- Upload tests use `SimpleUploadedFile` and an `override_settings(MEDIA_ROOT=<tmp_path>)` fixture, so tests never write into the repo.

#### 6. Factories

- `factory-boy` (3.3.3) is the only way to create test data for models. Direct `Model.objects.create()` in tests is avoided, so changes to required fields are made in one place.
- One factory module per app: `app/<feature>/tests/factories.py`. Shared base classes (for example, a tenant-scoped factory base) live in `backend/app/common/tests/factories.py`, so common behaviour is not copied (CLAUDE.md section 5a).
- Factories do not hold real-looking secrets, real email domains or real phone numbers. Use `example.com` addresses and generated values.
- Factories set only required fields. A test sets the field it is about, nothing more.
- The Amos pattern of a payload dict plus `create_*` helper per model maps to these factories. A helper class is not added on top of factory-boy.

#### 7. Mocking conventions and network blocking

- Mocking uses `unittest.mock` only (phase-00-spec.md, Part C section 2).
- Mock at the boundary, not inside the unit under test: the LLM provider, the embedding client, the HTTP client for website ingestion, the email sender, and the Celery or queue client. Business logic is not mocked.
- `autospec=True` is used for every mock of a real class or function, so a renamed method fails the test.
- Tests assert on behaviour (returned values, saved rows, audit events, raised errors), not on how many internal calls were made, unless the call itself is the requirement (for example, "the escalation notification is sent once").
- Mock where the name is used (`patch("app.agents.services.send_email")`), not where it is defined.
- **Network blocking (open item 4):** an autouse fixture in each service's root `conftest.py` replaces `socket.socket.connect` and `socket.socket.connect_ex` with a function that raises unless the destination is loopback (`127.0.0.1`, `::1`, `localhost`). Loopback is allowed because the Compose PostgreSQL and Redis services are reached over loopback in local and CI runs. Any other destination fails the test. No new package is added; the fixture uses `monkeypatch`.

#### 8. Test naming, organisation and red-phase cases

- Test files: `test_<unit>.py` inside `tests/`. Example: `app/agents/tests/test_services.py`.
- Test functions: `test_<behaviour>_<condition>` (for example, `test_list_returns_only_current_tenant_rows`). Names state the expected behaviour, not the method name.
- Test classes are used only to group related cases. No inheritance between test classes.
- Each test has one reason to fail. Multiple assertions are allowed when they check one behaviour.
- Each test has a docstring that states the behaviour in one sentence (Amos convention).
- Every endpoint gets a first test that an unauthenticated request returns 401.
- Every tenant-scoped endpoint gets a cross-tenant test using two-tenant fixtures (list, retrieve, modify, delete, forged ID, revoked or suspended membership).
- Folder layout for a Django app:

  ```
  app/<feature>/
    models.py
    views.py
    serializers.py
    services.py
    tests/
      __init__.py
      conftest.py
      factories.py
      test_models.py
      test_services.py
      test_views.py
      test_permissions.py
      test_security.py
  ```

- Security tests are in `test_security.py` or `test_permissions.py` for each app. They are never deleted to make a build pass (CLAUDE.md section 4).
- Markers: `@pytest.mark.security` for security cases, `@pytest.mark.integration` for tests that need Compose services, `@pytest.mark.unit` for fast tests, and `@pytest.mark.slow` for slow tests. CI can select by marker. All markers are registered in the config (section 1).
- **Red-phase test matrix:** the Amos DRF and FastAPI packs list the cases to write before code exists (model, serializer, permission, view, auth flow, service, task, signal, and migration cases). The matrix itself has not been fetched yet. Fetching `amos-drf-test-matrix.md` and the FastAPI red-phase checklist is the next step before Task 0.04 is approved.

#### 9. Coverage measurement

- coverage.py through pytest-cov (phase-00-spec.md, Part C). Branch coverage on.
- Threshold 80% for each service (section 1). Reported on every test run.
- Coverage omits migrations and test folders.

#### 10. CI merge gate

- **Rule:** no change merges to `main` until the GitHub Actions run for that change shows every test and every lint check passing. A failing, cancelled, or missing run blocks the merge. This applies to every PR, with no exceptions for small changes.
- **Required checks:** one workflow (`.github/workflows/ci.yml`, proposed in Phase 0 and created on approval) with a job per service:
  - Backend: `ruff check`, `ruff format --check`, the Django test run with `--create-db` against the Compose PostgreSQL 18 service, and the coverage gate (80%).
  - AI service: `ruff check`, `ruff format --check`, `mypy`, and `pytest` with the coverage gate.
  - Frontend: lint and the test command, once Task 0.04's frontend tooling decision is made.
- **Branch protection:** the required checks are set as required status checks on `main`, so GitHub blocks the merge button until they pass. Setting this up is an owner action in GitHub settings.
- **Lint tooling:** `ruff` and `mypy` are not in the approved stack list (phase-00-spec.md). Adding them needs owner approval, and their versions are confirmed on PyPI and through Context7 before they are pinned.
- **Reporting:** the test and lint results from the Actions run are reported with the command, discovered, passed, failed, skipped, and failure reasons (CLAUDE.md section 4, step 5). A local pass does not replace the Actions result.
- **No bypass:** failing checks are fixed, not skipped. Tests are never deleted or weakened to pass CI (CLAUDE.md section 4, step 9).

#### 11. Running tests and reporting

- The test command for each service is listed in CLAUDE.md section 10 once the code exists. It is not guessed here.
- A test run is reported with: command, discovered, passed, failed, skipped, and failure reasons (CLAUDE.md section 4, step 5).

#### 12. Decisions recorded at approval

1. **Runner:** pytest for Django and FastAPI. The Amos DRF `manage.py test` pattern is not used.
2. **`pytest-asyncio`:** approved for the AI service, `asyncio_mode = "auto"`.
3. **Coverage threshold:** 80% branch coverage per service, raised at phase close, never lowered.
4. **Network-blocking fixture:** approved, loopback allowed, no new package.
5. **PostgreSQL version check:** fail on any major version other than 18.
6. **Psycopg:** psycopg 3.
7. **CI merge gate:** every change merges only after its GitHub Actions run shows all tests and lint passing. Lint tooling (`ruff`, `mypy`) is approved; versions are confirmed on PyPI and through Context7 before pinning.

Note: this record reflects the owner's approval of the Task 0.04 proposal with its recommended options. Any option the owner did not intend must be raised before Phase 1 begins.

#### Acceptance check for Task 0.04

- [x] Owner approves the configuration in section 1.
- [x] Owner approves the test database strategy and `TestDb` helper.
- [x] Owner decides on the runner and `pytest-asyncio`.
- [x] Owner approves the coverage threshold and the network-blocking fixture.
- [x] Owner approves the CI merge gate and lint tooling.
- [ ] Red-phase test matrix reviewed against the Amos matrix (carried into Phase 1 test planning).

---

## Part E — Local development architecture (Task 0.05)

**Status:** Approved by project owner. Pins confirmed (section 4). Files are created in Phase 1 (backend) and Phase 6 (AI service), and at Task 0.05 implementation.

#### 1. Decisions

1. **Application processes on the host or in containers.** Recommended: only PostgreSQL and Redis run in Compose by default. Django, FastAPI, Celery, and the frontend run on the host (per phase-00-spec.md Part C section 4). They can also be started in containers with a Compose profile (section 5). Two modes keep the daily loop fast and still let the full stack run in one command.
2. **Celery worker.** Provisional. It stays out of the default stack and is added only if the ingestion decision (CLAUDE.md section 3) chooses Celery. The service block is written in section 5 and marked conditional.
3. **Image pins.** PostgreSQL and Redis are pinned to exact versions, not floating tags (section 4). The patch numbers need confirmation before approval (section 4a).
4. **pgvector.** The database image includes pgvector now, because the test database must match the target schema. The pgvector version is set in Task 7.05.

#### 2. Services

| Service | Image or source | Host port | Started by | Purpose |
|---|---|---|---|---|
| `postgres` | `pgvector/pgvector:<pinned 18.x tag>` | 5432 | default | Primary database and test database host |
| `redis` | `redis:<pinned 8.x tag>` | 6379 | default | Cache, rate limits, and the Celery broker if chosen |
| `django` | `backend/` built from `backend/Dockerfile` | 8000 | profile `app` | Core API (identity, tenants, RBAC, agents, conversations, audit) |
| `ai` | `ai/` built from `ai/Dockerfile` | 8001 | profile `app` | FastAPI and LangGraph service |
| `mailpit` | `axllent/mailpit:<pinned tag>` | 1025 (SMTP), 8025 (web UI and API) | default | Captures all outgoing dev email; nothing reaches a real inbox |
| `celery` | `backend/` image, worker command | — | profile `celery` (and `app`) | Background jobs, only if Celery is chosen |
| `celery-beat` | `backend/` image, beat command | — | profile `celery` (and `app`) | Runs scheduled tasks; exactly one instance, only if Celery is chosen |
| `frontend` | `frontend/` built from `frontend/Dockerfile` (Vite dev server) | 5173 | profile `app` | React single-page app |

Host-run mode (default): `docker compose up -d` starts `postgres` and `redis`. Then run Django on 8000, FastAPI on 8001, and Vite on 5173 from host virtual environments and `node_modules` (both git-ignored).

Container mode: `docker compose --profile app up -d --build` starts every service.

#### 3. Networking

- All services share one Compose network, `sharppace_dev`. Services reach each other by service name (`postgres`, `redis`, `django`, `ai`), not by `localhost`.
- Host-run applications reach the containers through published ports on `localhost`. Their `.env` uses `POSTGRES_HOST=localhost` and `REDIS_URL=redis://localhost:6379/0`.
- Only the ports in section 2 are published. The databases bind to `127.0.0.1` so they are not reachable from the LAN: `127.0.0.1:5432:5432` and `127.0.0.1:6379:6379`.
- The AI service is reached by the Django service at `http://ai:8001` in container mode and `http://localhost:8001` in host mode. Calls use the internal token in `AI_INTERNAL_TOKEN` (method set in Task 2.01).
- No service is exposed on a public interface in local development.

#### 4. Image pins

| Component | Pin | Source | Status |
|---|---|---|---|
| PostgreSQL | `18.7` (image `pgvector/pgvector:0.8.7-pg18-trixie`) | PostgreSQL release index (postgresql.org/docs/release/) and Docker Hub `pgvector/pgvector` tags | Confirmed |
| pgvector | `0.8.7` | Docker Hub `pgvector/pgvector` tags | Confirmed |
| Redis | `8.12.0` (`redis:8.12.0`) | Docker Hub `redis` tags (plain `8` tag points to the same digest) | Confirmed on Docker Hub; see 4a |
| Mailpit | `v1.34.1` (`axllent/mailpit:v1.34.1`) | Docker Hub `axllent/mailpit` tags | Confirmed |
| Python base image | Version from phase-00-spec.md Part C | Official `python` image, slim variant | Set when Dockerfiles are written |
| Node base image | Node LTS for the Vite version chosen in Phase 10 | Official `node` image | Set in Phase 10 |

Rules:

- No `latest` tag anywhere in Compose or Dockerfiles.
- Pins are updated in the same change that bumps the version in phase-00-spec.md Part C.

### 4a. Verification notes

- **PostgreSQL:** the newest 18.x listed on the official release index is 18.7. The release date was not shown on the index page.
- **Redis:** Docker Hub lists `8.12.0` as the newest 8.x tag. The Redis release-notes page lists 8.6 as the newest 8.x entry, with no dates. The two sources disagree. Docker Hub determines what is pulled, so `8.12.0` is pinned. Before the first pull, check the Redis release notes for 8.12 and confirm it is GA. If it is not GA, pin `8.6` instead.
- **pgvector:** 0.8.7 is the newest version tagged for PostgreSQL 18 (`0.8.7-pg18-trixie`, `0.8.7-pg18-bookworm`, `0.8.7-pg18`).
- **Mailpit:** `v1.34.1` is the highest stable tag on Docker Hub. `latest` and `edge` are not used.

#### 5. Compose file (created at Task 0.05 implementation)

Path: `docker-compose.yml` at the repository root. The file below is the full proposed content. All image tags are pinned to the values in section 4a.

```yaml
name: sharppace-dev

x-app-env: &app-env
  env_file: .env
  networks:
    - sharppace_dev

services:
  postgres:
    image: pgvector/pgvector:0.8.7-pg18-trixie
    restart: unless-stopped
    environment:
      POSTGRES_DB: ${POSTGRES_DB:?Set POSTGRES_DB in .env}
      POSTGRES_USER: ${POSTGRES_USER:?Set POSTGRES_USER in .env}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?Set POSTGRES_PASSWORD in .env}
    ports:
      - "127.0.0.1:5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
      interval: 5s
      timeout: 3s
      retries: 20
      start_period: 10s
    networks:
      - sharppace_dev

  redis:
    image: redis:8.12.0
    restart: unless-stopped
    command: ["redis-server", "--appendonly", "yes", "--save", "60", "1"]
    ports:
      - "127.0.0.1:6379:6379"
    volumes:
      - redis_data:/data
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 20
    networks:
      - sharppace_dev

  django:
    profiles: ["app"]
    build:
      context: ./backend
      dockerfile: Dockerfile
    <<: *app-env
    environment:
      POSTGRES_HOST: postgres
      POSTGRES_PORT: "5432"
      REDIS_URL: redis://redis:6379/0
      AI_SERVICE_URL: http://ai:8001
    ports:
      - "127.0.0.1:8000:8000"
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health/').status == 200 else 1)"]
      interval: 10s
      timeout: 3s
      retries: 10
      start_period: 20s

  ai:
    profiles: ["app"]
    build:
      context: ./ai
      dockerfile: Dockerfile
    <<: *app-env
    environment:
      REDIS_URL: redis://redis:6379/0
    ports:
      - "127.0.0.1:8001:8001"
    depends_on:
      redis:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8001/health').status == 200 else 1)"]
      interval: 10s
      timeout: 3s
      retries: 10
      start_period: 15s

  celery:
    # Conditional: include only if the ingestion decision chooses Celery (CLAUDE.md section 3).
    profiles: ["app", "celery"]
    build:
      context: ./backend
      dockerfile: Dockerfile
    <<: *app-env
    command: ["celery", "-A", "config", "worker", "--loglevel=info"]
    environment:
      POSTGRES_HOST: postgres
      POSTGRES_PORT: "5432"
      REDIS_URL: redis://redis:6379/0
      CELERY_BROKER_URL: redis://redis:6379/1
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy

  frontend:
    profiles: ["app"]
    build:
      context: ./frontend
      dockerfile: Dockerfile
    environment:
      VITE_API_BASE_URL: http://localhost:8000
    ports:
      - "127.0.0.1:5173:5173"
    networks:
      - sharppace_dev

  mailpit:
    image: axllent/mailpit:v1.34.1
    restart: unless-stopped
    ports:
      - "127.0.0.1:1025:1025"
      - "127.0.0.1:8025:8025"
    healthcheck:
      test: ["CMD", "/mailpit", "readyz"]
      interval: 15s
      timeout: 3s
      retries: 10
      start_period: 10s
    networks:
      - sharppace_dev

  celery-beat:
    # Conditional: include only if the ingestion decision chooses Celery. Never scale this service above one replica.
    profiles: ["app", "celery"]
    build:
      context: ./backend
      dockerfile: Dockerfile
    <<: *app-env
    command: ["celery", "-A", "config", "beat", "--loglevel=info", "--scheduler", "django_celery_beat.schedulers:DatabaseScheduler", "--enable-remote-control", "--hostname", "sharppace"]
    environment:
      POSTGRES_HOST: postgres
      POSTGRES_PORT: "5432"
      REDIS_URL: redis://redis:6379/0
      CELERY_BROKER_URL: redis://redis:6379/1
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "celery", "-A", "config", "inspect", "ping", "-t", "5", "-d", "celerybeat@sharppace"]
      interval: 30s
      timeout: 10s
      retries: 5
      start_period: 30s
    networks:
      - sharppace_dev

volumes:
  postgres_data:
  redis_data:

networks:
  sharppace_dev:
    name: sharppace_dev
```

Notes on the file:

- Secrets come only from `.env`, which is git-ignored. Compose fails with a clear message if `POSTGRES_PASSWORD` is missing. No secret value appears in the file.
- The `django` and `ai` services use `env_file: .env` for secrets such as `DJANGO_SECRET_KEY` and `AI_INTERNAL_TOKEN`, and override only hostnames in `environment`.
- `django` and `ai` are the only services whose healthcheck endpoints must exist. `/health/` (Django) and `/health` (FastAPI) are added in Phases 1 and 6 and are listed as dependencies of this task.
- The `frontend` service has no `env_file`, because `VITE_*` values are non-secret (phase-00-spec.md Part C section 3).
- `VITE_API_BASE_URL` is set in the file because it is a non-secret local default.
- `celery` is in the `celery` profile as well, so it starts only when the profile is requested.

#### 6. Environment configuration

- `.env.example` (committed) lists every variable name from phase-00-spec.md Part C section 3, with a one-line comment and a placeholder value. No real secret is ever written in it.
- `.env` (git-ignored) is created by each developer from `.env.example`. It is never committed (CLAUDE.md section 6).
- Each variable is added to `.env.example` in the change that first reads it (phase-00-spec.md Part B section 5).
- Local values for `POSTGRES_HOST` and `REDIS_URL` differ between host mode (`localhost`) and container mode (service names). The compose `environment` block in section 5 overrides them for containers, so the same `.env` works in both modes when only host mode is used with `localhost`.
- Production secrets come from the secrets manager (CLAUDE.md section 6), not from `.env`.

#### 7. Health checks

| Service | Check | Passes when |
|---|---|---|
| `postgres` | `pg_isready` | Server accepts connections for `POSTGRES_DB` |
| `redis` | `redis-cli ping` | Returns `PONG` |
| `django` | `GET /health/` | HTTP 200 (endpoint added in Phase 1) |
| `ai` | `GET /health` | HTTP 200 (endpoint added in Phase 6) |

Dependent services wait with `depends_on` `condition: service_healthy`, so the app never starts before its database.

#### 7a. Email and scheduling (added in revision 2)

**Mailpit instead of MailHog.** MailHog (Context7 `/mailhog/mailhog`) works, but it is no longer actively maintained, from my knowledge; verify before approval. Mailpit (Context7 `/axllent/mailpit`, High reputation) is the maintained successor with the same SMTP-capture purpose, a web UI and JSON API, and a built-in `readyz` healthcheck.

- SMTP on `1025` and web UI on `8025`, both bound to `127.0.0.1`.
- Django dev settings point at it: `EMAIL_HOST=mailpit` in container mode, `EMAIL_HOST=localhost` in host mode, `EMAIL_PORT=1025`, no auth, no TLS. The emails are viewed at `http://localhost:8025`.
- The test settings keep the in-memory email backend (Task 0.04). Mailpit is for manual and dev-server checks only, so tests never depend on it.
- Mailpit's `--smtp` and `--listen` flags set the bind addresses; the defaults `[::]:1025` and `[::]:8025` are used inside the container (Context7).

**Celery beat as a separate service.** Context7 (`/celery/celery`) confirms that beat is a separate process and that only one scheduler may run for a schedule at a time, or tasks run twice.

- A dedicated `celery-beat` service runs with `--scheduler django_celery_beat.schedulers:DatabaseScheduler`. Schedules live in PostgreSQL, so no `celerybeat-schedule` file needs a writable directory. This requires the `django-celery-beat` package (Context7 `/celery/django-celery-beat`), which is not in the approved stack and needs owner approval.
- Without `django-celery-beat`, the schedule is `beat_schedule` in settings. That works, but schedules cannot be changed without a deploy. Recommended: use `django-celery-beat` so schedules are editable in the Django admin.
- Liveness uses `--enable-remote-control` and `celery inspect ping` against `celerybeat@sharppace`. Context7 notes this works on the Redis transport and needs Celery 5.7 or later. Celery is pinned at 5.7.0 in Part C, so this is supported.
- The `celery worker -B` embedded-beat shortcut is not used. Context7 says it is for a single node only and is not recommended for production. The `worker --beat --scheduler django` form in the django-celery-beat docs is dev-only and is not added here.
- Exactly one beat replica. A duplicated beat sends every scheduled task twice. The compose file must never scale this service.
- `django_celery_beat` migrations: `python manage.py migrate django_celery_beat`. Rollback: `python manage.py migrate django_celery_beat zero`. This is a schema change, so the migration is proposed and reviewed under CLAUDE.md section 4 step 10 before it is applied.

#### 7b. Further recommendations for a better dev experience (proposals only)

Each item below adds something to the stack or changes a workflow. None is applied without approval (CLAUDE.md section 9).

1. **Separate dev settings module.** `config/settings/dev.py` that imports base settings and sets `DEBUG` and the Mailpit email values. Keeps `test.py` strict and `production.py` secure. Standard Django layout, no new package.
2. **Pre-commit hooks.** `pre-commit` running `ruff check` and `ruff format --check` on staged files, so lint failures are caught before the CI gate in Task 0.04 section 10. Needs approval as a new package.
3. **Flower for Celery monitoring.** A web UI for tasks and workers, in a `monitoring` profile, dev only. Useful once Celery tasks exist. Needs approval as a new package and must not be exposed beyond loopback.
4. **Task runner.** A `Makefile` (or `justfile`) wrapping the compose and test commands, so the commands in CLAUDE.md section 10 have one entry point. No package needed; it is a new root file, so it needs approval.
5. **Redis database numbers.** Cache on DB 0 and the Celery broker on DB 1 (already in the compose file). Keeps cache flushes from deleting queued tasks.
6. **Dev data seeding.** A management command that creates two demo tenants for manual testing. It would be used by the two-tenant tests too, so it reuses `TestDb` factories rather than copying them (CLAUDE.md section 5a). Deferred to Phase 2, when the models exist.
7. **Healthcheck gating for every app container.** Already in section 5. Recommended to keep, so `docker compose --profile app up` reports a real readiness state.

#### 8. Common commands (for CLAUDE.md section 10, after approval)

These commands are proposed here and are recorded in CLAUDE.md only after the files exist (CLAUDE.md section 10: "Do not guess commands").

- Start the databases: `docker compose up -d postgres redis`
- Start the full stack: `docker compose --profile app up -d --build`
- Stop everything, keep data: `docker compose down`
- Stop everything and delete data: `docker compose down -v` (destructive; owner confirmation required)
- Show logs: `docker compose logs -f <service>`

#### 9. Security impact

- Databases and Redis are bound to `127.0.0.1` only (section 3).
- No secrets in the Compose file, Dockerfiles, or images. Secrets are passed at run time from `.env`.
- Images are pinned, so a silent upstream change cannot alter local behaviour.
- The `app` profile runs the application as containers, so the local stack matches the deployment shape more closely. Deployment itself is Phase 9 (Terraform), and is not covered here.
- The Redis service runs without a password for local development. This is acceptable only because it is bound to loopback. A `requirepass` setting from `REDIS_PASSWORD` is proposed as a follow-up if the owner wants it.

#### 10. Test mapping

| Requirement | How it is verified | Where |
|---|---|---|
| `postgres` accepts connections on the pinned version | `docker compose up -d postgres`, then `docker compose exec postgres psql -U $POSTGRES_USER -c "SHOW server_version;"` | Manual at approval; repeated in CI integration job (Task 0.04 section 10) |
| `TestDb` version check passes | Django test run with `--create-db` | Backend test job |
| No secret in committed files | `git grep` for the secret variable values in the repo | Review step, plus secret scanning in CI (proposed) |
| `.env` ignored | `git check-ignore .env` | Review step |
| Redis reachable from host and container | `redis-cli -h 127.0.0.1 ping` and `docker compose exec django ...` in container mode | Manual |

#### 11. Decisions recorded at approval

1. Confirm the latest PostgreSQL 18.x patch and the pgvector image tag for it (section 4a).
2. Confirm the latest Redis 8.x patch and the `redis:8.x` Docker Hub tag (section 4a).
3. Choose host-run plus containers profile (recommended) or containers only (section 1, decision 1).
4. Confirm Celery or Lambda + SQS. The `celery` service stays conditional until then (section 1, decision 2).
5. Confirm the health endpoint paths `/health/` and `/health` are acceptable.
6. Confirm the Redis password decision (section 9).
7. Approve Mailpit (replacing MailHog) and its pinned tag (section 7a).
8. Approve `django-celery-beat` as a new package, and the beat schedule approach (section 7a).
9. Choose which of the section 7b recommendations to adopt. Items 2, 3, and 4 need approval before they are added.

#### Acceptance check for Task 0.05

- [x] Owner approves the service list and profiles (sections 2 and 5).
- [x] Owner approves the networking and port binding (section 3).
- [x] PostgreSQL 18.x, pgvector, Redis 8.x, and Mailpit pins confirmed and set (section 4).
- [x] Owner approves the environment configuration approach (section 6).
- [x] Owner approves Mailpit, `django-celery-beat`, and the section 7b recommendations.
- [ ] Redis 8.12 GA status checked before first pull (section 4a).

---

## Part F — Architecture documentation review (Task 0.06)

**Status:** Approved by project owner. Option 1 of section 5 is recorded as the decision: the four design documents (database ERD, RBAC design, security and privacy strategy, API boundaries) are the Phase 0 baseline, and the corrections in section 3 are follow-ups. Sources: Master Roadmap Task 0.06 and Phase 0 acceptance criteria; PRD sections 7 and 11.4; the diagrams in `docs/engineering/architecture/`.

#### 1. Result summary

Roadmap 0.06 asks for seven items to be verified as available and consistent. Four are missing as documents, and three of those four are in the PRD's security and privacy scope.

| # | Required item | Found | Consistent with the rest | Action |
|---|---|---|---|---|
| 1 | Application architecture | Yes (`architecture/architecture-diagram.png`) | Mostly; see section 3 | Fix the findings in section 3 |
| 2 | Agent execution sequence | Yes (`architecture/customer-journey-diagram.png`) | Mostly; see section 3 | Add the missing branches in section 3 |
| 3 | Deployment architecture | Yes (`architecture/deployment-diagram.png`) | Partly; see section 3 | Fix the findings in section 3 |
| 4 | Database ERD | Yes, two files: `architecture/database-erd.md` (Mermaid, 40 entities) and `architecture/database-erd-logical.md` (logical design) | Yes for entity coverage; two sources of truth, see section 3 finding 10 | Consolidate and approve (section 4, item A) |
| 5 | RBAC design | Yes: `architecture/rbac-design.md` (v1.1) | Yes for roles and scopes; RLS wording matches | Approve (section 4, item B) |
| 6 | Security and privacy strategy | Yes: `architecture/security-and-privacy-strategy.md` (SHARP-21, v1.0) | Covers threats, prompt injection, SSRF, retention, CI gates; see finding 12 | Approve (section 4, item C) |
| 7 | API boundaries | Yes: `architecture/api-boundaries.md` (v1.0) | Yes, with gaps; see finding 11 | Approve after fixes (section 4, item D) |

Phase 0 acceptance requires that "architecture dependencies are understood". That can be met for the three diagrams now, but not for the four missing documents. Items A–D need an owner decision on timing (section 5).

#### 2. Scope checked against the PRD

The diagrams were checked against these PRD constraints:

- Read-only tools first. The architecture diagram routes all tool calls through a Controlled Tool Gateway, and the sequence re-checks permission and tenant scope at step 22. This matches the rule that the agent never autonomously refunds, cancels, or changes account details.
- Escalation to a human is shown (sequence steps 36–42), and the sequence waits for human review. This matches the rule that the agent must not claim a human has acted until the platform confirms it.
- Tool permissions are outside the LLM. The sequence shows the LLM provider only generating and proposing responses (steps 28–29). The gateway and RBAC sit in Django.
- Webhook signature verification is shown (architecture diagram, sequence step 3).
- Signed internal requests from Django to FastAPI are shown (sequence step 9–10).
- Ingestion is manual and bounded. The diagram shows only a Website and Document Ingestion job queued through Celery, with no scheduled crawl. The Celery Beat Scheduler appears in both diagrams, which needs a scoping note (section 3, finding 6).

#### 3. Consistency findings

Each finding is a discrepancy between the diagrams or between a diagram and the approved decisions. None changes an approved decision; each needs a correction to a diagram or to the spec.

1. **Database shape differs between diagrams.** The architecture diagram shows `pgvector` and `PostgreSQL` as two separate data stores. The deployment diagram shows one `Managed PostgreSQL + pgvector` store. Phase 0 (`phase-00-spec.md` Part C section 4 and Part E) uses one PostgreSQL 18 server with the pgvector extension. **Correction:** show one PostgreSQL store with pgvector in the architecture diagram, or state why pgvector is separate in production.
2. **Webhook verification is not in the deployment diagram.** The architecture diagram has Webhook Verification at the edge. The deployment diagram shows only the HTTPS Ingress / WAF. **Correction:** add the webhook verification step to the ingress path in the deployment diagram, so both diagrams show the same edge.
3. **Object storage has no owner in the architecture diagram.** Private Object Storage appears in both diagrams, but the architecture diagram shows no component that writes to it (ingestion does, per the arrows). **Correction:** label what stores what (uploaded documents and the chunking output) in the architecture diagram.
4. **Secrets store is missing from the architecture diagram.** The deployment diagram has a Managed Secrets Store. The architecture diagram has no secrets path, though CLAUDE.md section 6 requires secrets to come from a secrets manager. **Correction:** add the secrets manager to the architecture diagram with a single arrow to Django, FastAPI, and Celery.
5. **Sequence has no failure branch for the tool gateway or retrieval.** Step 43 covers an execution failure, but it does not show a rejected tool request (permission or tenant check failure) or a knowledge request with no permitted results. Both must escalate, not guess. **Correction:** add two alt branches to the sequence: "tool request rejected by RBAC" and "no permitted knowledge found", each ending in escalation or a safe fallback.
6. **Celery Beat scope is not documented.** Both diagrams show a Celery Beat Scheduler. Phase 0 Part E section 7a requires exactly one beat replica and no scheduled crawling in the MVP (CLAUDE.md section 2). Neither diagram says what beat schedules. **Correction:** annotate the beat node with "one replica; schedules only manual-trigger housekeeping in the MVP; no scheduled website crawling". Owner to confirm the MVP scope of beat.
7. **Missing Mailpit in the deployment view is intentional, but undocumented.** Mailpit is dev-only (Part E). The deployment diagram correctly omits it. **Correction:** none to the diagram; a one-line note in the deployment diagram's caption, saying dev-only components are excluded, prevents confusion.
8. **Customer channels are a single box.** The architecture diagram shows "Website Chat / Email / Messaging" as one source. The PRD and phase plan treat email and messaging as separate channel adapters, and webhook verification is per channel. **Correction:** either split the channel box per channel, or note that verification is per channel adapter.
9. **Production AI service is not labelled as internal-only in the deployment diagram.** The FastAPI runtime is in the private network, which is right, but the arrow from the reverse proxy to FastAPI labels it "Authenticated internal route". That implies a route the public can reach. **Correction:** label it "Internal only; not reachable from the public network" and confirm the proxy does not route to it.

10. **Two ERD sources.** `architecture/database-erd.md` (Mermaid) and `architecture/database-erd-logical.md` (logical design, section 2) describe the same entities. Both are pending. CLAUDE.md section 5a forbids duplicated logic, and this applies to design docs too. **Correction:** keep `architecture/database-erd.md` as the diagram and the logical document as the text, with one shared status, or merge them. `architecture/database-erd.md` also has no title, status, or version header.
11. **API boundaries gaps.** `architecture/api-boundaries.md` has no response envelope (`ok` / `message` / `results`). That is an open decision in CLAUDE.md section 3, so the doc must mark it as open, not leave it silent. Its header also gives the path `docs/architecture/api-boundaries.md`, which does not exist. The repo uses `docs/engineering/`. **Correction:** add the envelope as an open decision and fix the path.
12. **Security strategy and approved decisions.** `architecture/security-and-privacy-strategy.md` covers the baseline in PRD 11.4 and SHARP-21, including retention (section 7) and provider review (section 9). Its controls point to tests and evidence, which is correct. It does not name the auth method, which is open (Task 2.01). **Correction:** reference Task 2.01 as the owner of the auth decision, so the strategy does not appear to choose it.
13. **Owner approval status is inconsistent.** Four of the five new docs are marked draft, proposal, or baseline, and none records owner approval. The roadmap is also still marked draft. **Correction:** each doc gets one status line that says whether the owner has approved it, and the approval is recorded in the same change that moves the task.

#### 4. Existing documents: what needs owner review

The four documents below were added to the repo after this review was drafted. Each is checked against the roadmap item it covers. Approval means the owner accepts the document as the Phase 0 baseline. Findings 10–13 are the blockers.

- **A. Database ERD** (`architecture/database-erd.md`, `architecture/database-erd-logical.md`). Covers identity, authorization, operational teams, agents, knowledge, conversations, and audit. The Complete doc says it "accept[s] this logical ERD as the baseline" and that physical types and RLS SQL come later. That matches the Phase 1 plan.
- **B. RBAC design** (`architecture/rbac-design.md`). Defines allow-only grants, the `all` / `team` / `assigned` / `own` scopes, owner safeguards, and acceptance tests. It is consistent with the PRD's RBAC requirement and with the tenant-isolation rules in CLAUDE.md section 6.
- **C. Security and privacy strategy** (`architecture/security-and-privacy-strategy.md`). Covers the threat model, prompt injection, SSRF, data retention, provider review, and CI gates.
- **D. API boundaries** (`architecture/api-boundaries.md`). Defines the public API, the Django to FastAPI contract, tool boundaries, and data ownership. See finding 11.

The "missing" statements in sections 1 and 2 are superseded by this section.

#### 4a. Original gap analysis (superseded)

These four were required by the roadmap, and were absent when this review was first drafted. Each describes what the document must contain. Section 4 above records that they now exist.

**A. Database ERD** (`docs/engineering/architecture/database-erd.md`). Mermaid `erDiagram` for the core tables: organisation (tenant), user, membership and role, agent, knowledge source and document, chunk and embedding, conversation, message, escalation, integration, audit event. Each relationship is labelled. Tenant-scoped tables show the tenant foreign key explicitly. The roadmap says models must match the approved ERD (Phase 3 and Phase 4), so the ERD must exist before Phase 1 model work.

**B. RBAC design** (`docs/engineering/rbac-design.md`). Roles and capabilities (owner, admin, manager, agent, read-only), a capability matrix per resource, the rule that membership must be active (revoked and suspended memberships deny), where each check runs (Django permission class, service layer, and FastAPI re-check of the signed context), and the cross-tenant test cases that Task 0.04 section 8 requires.

**C. Security and privacy strategy** (`docs/engineering/security-and-privacy-strategy.md`). Covers: authentication and token strategy (open decision, Task 2.01); tenant isolation layers; prompt-injection handling for customer messages, uploaded documents, and scraped content; SSRF controls for website ingestion (allowlist, private-IP blocking, redirect validation); secrets handling; audit content rules (no secrets, minimal message content); personal-data minimisation; retention and deletion rules (PRD 11.4 says these must be defined before real customer onboarding); and logging rules. PRD 11.4 and SHARP-21 both assign this document.

**D. API boundaries** (`docs/engineering/api-boundaries.md`). Lists every call that crosses a boundary: browser to Django (public API); customer channel to Django (webhook); Django to FastAPI (signed internal request); FastAPI to Django (tool gateway, knowledge query, both signed); Celery to Django data and external providers; and the outbound provider calls (LLM, embedding, email, commerce). For each, it states the auth method, the response envelope (open decision, CLAUDE.md section 3), and the timeout and retry policy. Without this, the envelope and token decisions can drift between services.

#### 5. Decision recorded at approval

1. **Create A–D now, before Phase 1.** Recommended. The ERD and RBAC design are needed before Phase 1 model work. The security and privacy strategy must exist before real customer onboarding, and the API boundary doc fixes the contract between Django and FastAPI. Four documents, all drafted as Markdown proposals for review.
2. **Create A and B now; schedule C and D into the phases that need them.** C has an earlier deadline than the phase plan suggests, because PRD 11.4 requires it before real onboarding. This option is only acceptable if you confirm that date.
3. **Accept the diagrams as the Phase 0 architecture record and defer A–D.** This does not meet the roadmap's wording for 0.06 ("available"), and it would mean the Phase 1 ERD and Phase 3 RBAC are designed without a reviewed document. Not recommended.

#### 6. Proposed corrections to the diagrams

Corrections 1–9 in section 3 are proposed as edits to the diagram sources. The diagrams are PNGs exported from Mermaid, and their Mermaid source is not in the repo. Before editing, the source for each diagram must be added to the repo (for example `docs/engineering/diagrams/*.mmd`), so the corrections can be made and reviewed as text. This is a small change, and it is proposed as the first step of the correction work.

#### 7. Test mapping (documentation checks)

Documentation has no unit tests. Each check below is verified by a reviewer reading the document against the source it names.

| Check | Source compared | Done when |
|---|---|---|
| Diagrams agree on data stores | Architecture vs deployment diagrams and phase-00-spec.md Part E | Finding 1 is corrected |
| Edge path is identical in both diagrams | Architecture vs deployment | Finding 2 is corrected |
| Every secret reader uses the secrets manager | Architecture diagram and CLAUDE.md section 6 | Finding 4 is corrected |
| Sequence covers all tool and knowledge failure paths | Sequence diagram and PRD tool rules | Finding 5 is corrected |
| Beat scope matches the MVP ingestion rule | Diagrams and CLAUDE.md section 2 | Finding 6 is corrected and owner confirms scope |
| Documents A–D exist and cover the listed contents | Section 4 | Each document is approved |

#### 8. Follow-ups carried from approval

1. Choose the option in section 5 (recommended: option 1).
2. Confirm the MVP scope of Celery Beat (finding 6).
3. Confirm the date for the security and privacy strategy (PRD 11.4 requires it before real onboarding).
4. Approve adding the Mermaid source files to the repo so the diagrams can be corrected as text (section 6).

#### Acceptance check for Task 0.06

- [x] Owner chooses the documentation option (option 1).
- [x] Design documents A–D are accepted as the Phase 0 baseline (section 4).
- [ ] Findings 1–13 are corrected in the diagrams and documents (tracked as follow-ups; see section 8).
- [ ] Celery Beat MVP scope confirmed by owner (finding 6).
- [ ] Security and privacy strategy date confirmed before real customer onboarding (PRD 11.4).
