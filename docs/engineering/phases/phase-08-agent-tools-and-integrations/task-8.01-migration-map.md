# Task 8.01 — `ai/` to `agents/customer-support-agent/` migration map

Status: inspected on branch `phase-08` (2026-12-11). **Nothing has been moved.** The move itself is Task 8.04 (revised Phase 8 sequence). This map is the 8.01 deliverable the 8.04 work will follow.
Companion documents: `PHASE-08-MULTI-AGENT-REVISED.md` (approved phase plan), `docs/engineering/proposals/TASK-8.01-MULTI-AGENT-ARCHITECTURE.md` (ADR).

## 1. Findings that change the plan

| # | Finding | Evidence | Consequence |
|---|---|---|---|
| F-1 | `main` does **not** contain `ai/` at all. Phase 6 and 7 live only on `phase-07` (`main..phase-07` is 11 commits, including `8b3b445` Phase 6 and `644d419` Phase 7). The plan says "cut `phase-08` from `main`". | `git log main..phase-07` | `phase-08` was cut from `phase-07` HEAD instead, so `ai/` exists. Phase 6 and 7 must be merged to `main` through the normal PR path before Phase 8 is merged. **Owner to confirm.** |
| F-2 | The signing scheme described in the revised plan ("newline-joined, `sorted_query`, `X-Key-Id`, up to 2 keys") is **not** what the code does. Django and the AI service both use `METHOD.path.timestamp.nonce.sha256(body)`, headers `X-SharpPace-Timestamp/Nonce/Signature`, one token (`AI_INTERNAL_TOKEN`), no key id, no query. | `ai/src/infrastructure/internal_auth.py:5`, `backend/app/knowledge/internal_auth.py:47-49` | `packages/agent-contracts/signing.py` is tested to be **byte-compatible** with the current scheme (vectors in `packages/agent-contracts/tests/vectors/hmac_v1.json` were generated from the existing code). `X-Key-Id` is added as a selector header that is not part of the signed string, so rotation works without breaking Django. Signing the query string is **not** adopted: current signed routes have none. **Owner decision needed** if you want it. |
| F-3 | Compose and defaults use port **8001** and host name `ai` (`AI_SERVICE_BASE_URL` default `http://ai:8001`). | `docker-compose.yml:87-101`, `backend/app/app_settings/settings/base.py:233` | After the move, Django must point at `platform-planner`, not the support agent (Hop 1). Port and name for the planner are an 8.02 choice. |
| F-4 | `README.md` line 106 says the AI service "is not in `docker-compose.yml` yet", but `ai`, `ai-worker` and `ai-beat` are in Compose under profile `app`. | `README.md:106`, `docker-compose.yml:87,140,157` | Fix the README in 8.04. |
| F-5 | There is no CI workflow for `ai/` (only `backend-ci.yml` and `enforce-promotion-source.yml`). | `.github/workflows/` | The plan's "tests pass in CI" needs an `agents-ci.yml`, created in 8.04. |
| F-6 | `ai/.venv`, `.coverage`, caches and `.claude/settings.local.json` are local, untracked artefacts. | `ls ai` | Must not be moved with `git mv`. `.venv` is recreated. |

## 2. Source-to-destination map

Method: `git mv` so history follows (`git log --follow` still works). One commit for the pure move, with no content edits in it, so it can be reverted alone.

| Source | Destination | Notes |
|---|---|---|
| `ai/src/` | `agents/customer-support-agent/src/` | Whole tree. Python package name stays `src`, so no import changes in the move commit |
| `ai/tests/` | `agents/customer-support-agent/tests/` | `ai/tests/integration/conftest.py:30` uses `Path(__file__).resolve().parents[2]` to find the service root. Depth is unchanged, so `AI_DIR` still resolves, but the same file set `REPO_ROOT = AI_DIR.parent`, which is now `agents/`, so the `.env` lookup failed and the DB integration tests skipped. Fixed in 8.04 (`parents[1]`) |
| `ai/migrations/` (`env.py`, `versions/0001_knowledge_store.py`) | `agents/customer-support-agent/migrations/` | Revision id unchanged, so `alembic check` and `alembic upgrade head` behave the same on an existing database |
| `ai/alembic.ini` | `agents/customer-support-agent/alembic.ini` | `script_location` is relative; verify |
| `ai/pyproject.toml` | `agents/customer-support-agent/pyproject.toml` | `fail_under` (80%), pytest `filterwarnings`, `asyncio_mode` all travel with it |
| `ai/requirements/` | `agents/customer-support-agent/requirements/` | Add `-e ../../packages/agent-contracts` in 8.04 (not in the move commit) |
| `ai/Dockerfile` | `agents/customer-support-agent/Dockerfile` | Build context must become the **repo root** (or `./`) so it can `COPY packages/agent-contracts`. Edited in a separate commit |
| `ai/.venv`, `ai/.coverage`, `ai/.*_cache`, `ai/.claude` | not moved | Local only; recreate the venv at the new path |

## 3. Reference edits (separate commit after the move)

| File | Line(s) | Change |
|---|---|---|
| `docker-compose.yml` | 87-101 (`ai`), 140-155 (`ai-worker`), 157-170 (`ai-beat`) | Rename services to `customer-support-agent`, `customer-support-worker`, `customer-support-beat` (or keep names; owner choice). `build.context` to repo root with `dockerfile: agents/customer-support-agent/Dockerfile`. Remove the host port publish (private agent, Hop 2 only). Add a `platform-planner` service. Celery app path `src.modules.knowledge.ingestion.worker:celery_app` is unchanged |
| `backend/app/app_settings/settings/base.py` | 204-205, 233 | `AI_SERVICE_BASE_URL` now names the **planner**. Add per-hop key settings (`DJANGO_TO_PLANNER_KEYS`; the support agent's `AGENT_TO_DJANGO_KEYS` for the existing callback routes). Keep `AI_INTERNAL_TOKEN` working until Django is migrated to the shared signer, then remove it |
| `backend/app/knowledge/domain_check_client.py` | 73-75 | Django calls the AI service for domain verification and purge. Decide: route through the planner, or keep a direct Django-to-support-agent hop for the knowledge admin routes. The plan says Django calls the planner only, so this needs an explicit planner passthrough or an owner-approved exception. **Open question Q-2** |
| `backend/app/knowledge/internal_auth.py` | whole file | Replace its local `sign_request` with `agent_contracts.signing` (vectors already prove equality). Keep the Redis `djnonce:` replay check |
| `backend/app/app_settings/celery.py` | 7 | Comment path |
| `scripts/run-ai-tests.ps1` | 2, 5-6, 19, 23, 31 | Rename to `run-agent-tests.ps1` with a project argument, or add one per project; `$AiApp` path to `agents/customer-support-agent` |
| `README.md` | 84-106 | Paths, test commands, and the stale "not in Compose" sentence (F-4) |
| `.github/workflows/` | new | `agents-ci.yml`: ruff, mypy, pytest with coverage for `packages/agent-contracts`, `agents/platform-planner`, `agents/customer-support-agent` |
| `.idea/sharppace-ai.iml` | source folders | Local IDE metadata. Update locally; do not commit machine-specific edits |
| `.env.example` | AI block | Per-hop key variables; remove nothing until Django is migrated |
| `docs/engineering/phases/phase-0x-*/…` and `CLAUDE.md` | many `ai/` mentions | Historical records stay as they are. Update `CLAUDE.md` only where it states current paths (§4 FastAPI "slices under `ai/src/modules/`", §10 commands) in the same change as the move |
| `docs/engineering/phases/phase-00-development-foundation/phase-00-spec.md` | line 79 mentions `tools/` under `ai/` | Update the Part A layout to the `agents/` layout in 8.04 |

## 4. Verification after the move (8.04 acceptance)

1. `python -m pytest` in `agents/customer-support-agent`: the same counts as the last green run on `phase-07` (AI **530 passed, 2 skipped** measured before the move in 8.04; the 429 first written here was stale; the two skips are the opt-in HNSW gate and real Bedrock eval). Any difference is a defect in the move.
2. `alembic check` and `alembic upgrade head` against a throwaway Postgres give no diff.
3. `celery -A src.modules.knowledge.ingestion.worker:celery_app inspect ping` (worker starts) and beat starts.
4. Backend: `.\scripts\run-backend-tests.ps1` unchanged count (**1404 passed, 1 xfailed** at last record) after Django's settings edits.
5. `docker compose --profile app up -d` brings up planner and support agent healthy. In dev the support agent keeps a **loopback-only** host port because host-run Django calls it for the knowledge admin routes (Q-2); in deployed environments it publishes no port. Verified in 8.04 with a two-container smoke test.
6. `git log --follow` on a sample file shows pre-move history.

## 5. Rollback

- Pure move commit: `git revert <move-commit>` restores `ai/` exactly; the reference-edit commit is reverted first.
- No database change is made by the move (same Alembic revision, same schema), so no data rollback exists to do.
- Compose and Django settings changes are config-only and revert with their commit.

## 6. Open questions for the owner

| Id | Question | Recommendation |
|---|---|---|
| Q-1 | Confirm branching `phase-08` from `phase-07` (F-1), and when Phase 6/7 merge to `main` | Open the Phase 6/7 PR first so `main` holds `ai/` |
| Q-2 | Django's knowledge routes (domain check, purge, refresh) call the AI service directly today. Should they go through the planner, or stay a direct Django to support-agent hop? | Keep a direct hop for these admin-plane routes and document it as the one exception, since they are not chat traffic. Routing them through a stateless planner adds a hop with no benefit |
| Q-3 | Sign the query string in the shared canonical string (as the plan text says)? | No for now. It breaks byte-compatibility with the running Django and AI code, and no signed route uses a query |
| Q-4 | Compose service names after the move | Rename to match the folders; update Django env in the same commit |
