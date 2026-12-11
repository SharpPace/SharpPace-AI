# CLAUDE.md — SharpPace AI

SharpPace is a multi-tenant SaaS platform where SMEs build AI business-operations agents. The MVP is one customer-support and enquiry-handling agent for e-commerce pilot businesses. Read this file first, then the documents below.

## 1. Source of truth (in order)

1. `docs/product/PRD.md` (v0.4): product scope, exclusions, acceptance criteria. Scope is fixed unless the project owner changes it.
2. `docs/engineering/Master-Development-Roadmap.md` (v1.0, draft): the development process, phases, and governance. Its rules override any Amos pack on process.
3. `docs/engineering/*.png`: architecture, deployment, and customer-journey diagrams.
4. Amos packs (via the `amos-remote` MCP): style and patterns only. They never override 1 or 2.

If sources conflict, stop and report the conflict. Do not pick one silently.

## 2. Fixed decisions (do not change without owner approval)

- **Frontend:** React + Vite + JavaScript/JSX + Material UI. **TypeScript is prohibited.** Do not create `.ts` or `.tsx` files.
- **Core backend:** Django + Django REST Framework (identity, tenants, RBAC, agents, knowledge metadata, conversations, audit).
- **AI service:** FastAPI + LangGraph (agent execution, retrieval, tool orchestration, escalation decisions).
- **Data:** PostgreSQL, pgvector where appropriate, Redis, background jobs.
- **Cloud:** Docker, Docker Compose, Terraform, AWS, GCP. AWS and GCP stay independently deployable with separate databases. No active-active sync.
- **Ingestion:** manual, bounded website refresh only. No scheduled crawling in the MVP.
- **Actions:** read-only tools first. The agent must never autonomously refund, cancel, take payment, change account details, or make financial commitments.
- **Escalation:** uncertain, sensitive, unauthorised, or failed cases go to a human. The agent must not claim a human has acted until the platform confirms it.

## 3. Open decisions (ask before building the area they affect)

- Backend auth and token strategy (roadmap Task 2.01).
- LLM provider: Bedrock, OpenAI, or other (roadmap 6.04).
- Embedding model and vector dimension (roadmap 7.05).
- Whether ingestion runs on Celery or Lambda + SQS.
- Whether GCP gets the AI workload or stays deferred.
- First e-commerce platform integration and the pilot's order-verification method.
- API response envelope (for example, the Amos `ok` / `message` / `results` shape).

## 4. Process: backend (Django and FastAPI)

The roadmap governs backend work. It differs from the Amos packs, which describe direct TDD in the IDE.

**Exception: Phases 8 and 9 (owner and company decision, 2026-12-11).** Phase 8 (agent tools and integrations) was reviewed again and changed heavily, so for Phases 8 and 9 only, Claude may write and edit backend application code directly in the IDE (Django and FastAPI), not only tests. Everything else in this section and the rest of this file still applies, with these changes:

- Steps 6 and 7 (a full-code proposal file, then `AWAITING PROJECT-OWNER APPROVAL`) and the "tests are the only backend files I may create or edit" rule in step 4 do not apply to Phase 8 and 9 tasks. Claude still writes a short plan per task first: behaviour, files, cases, security and permission cases. For a task with an open decision (section 3), Claude asks before building.
- Still required: one task at a time, the source check in section 8a (Amos pack, Context7 at the pinned version, record sources and recommendations in the plan), tests written first and shown failing, then code written to make them pass. Never weaken or delete a valid test, and never weaken a security check.
- Relaxed for Phases 8 and 9 (owner decision, 2026-12-11): Claude may generate and apply Django migrations (step 10) and add dependencies (section 9) without waiting for approval. Each task's plan must still state the schema change and its rollback, and each new dependency with its pinned version and reason, and `docs/engineering/task-status.md` must record them. New dependencies must be justified by Context7 or the pack docs, and must not conflict with a fixed decision (section 2).
- Still required: owner approval for Terraform and cloud changes (section 7) and any change to a fixed decision (section 2).
- **Tests first, per task.** For each task, write all of that task's RED tests first (behaviour, security, permission, cross-tenant, failure and edge cases), run them, and show them failing for the right reason. Only then write the code. Do not write code before the task's RED tests exist, and do not start the next task's tests until the current task is green and its bookkeeping is done.
- Claude reports actual test results (command, discovered, passed, failed, skipped, reasons) and updates `docs/engineering/task-status.md` in the same change.
- The one-task-at-a-time rule stays: do not start the next task until the current one is tested and its bookkeeping is done.
- This exception ends after Phase 9. From Phase 10 on, steps 4 to 9 apply as written.

**One task at a time.** Work on exactly one task at a time, and write exactly one proposal per task, as in Phase 1. Do not write consolidated, phase-wide, or multi-task proposals, and do not start the next task or draft its proposal until the current task is approved, incorporated, tested, and its §9 bookkeeping is done. The proposal for the open task is the only file in `docs/engineering/proposals/`. Write every file in full, flat — no placeholders or ellipses — with the code, the recommendations, and the test-mapping table for that task (see step 6).

1. Identify the phase and task. Do not start a different task without permission.
2. Inspect the repo, the PRD, and the relevant architecture docs. Do not assume unapproved code exists.
3. Write a test plan: behaviour, files, cases, security and permission cases, expected failures.
4. Write tests in the IDE. Tests are the only backend files I may create or edit directly.
5. Run them and report: command, discovered, passed, failed, skipped, failure reasons.
6. Before writing any proposal, complete the source check in section 8a. Then write the proposal for this one task as a Markdown file, `docs/engineering/proposals/task-<id>-proposal.md`, and summarise it in the conversation. Include every file in full, with exact paths, dependencies, database impact, security impact, every recommendation (from the §8a source check and your own review, each with cost and risk), and a test-mapping table. Do not use placeholders or ellipses. List every source consulted and what it changed.
7. End with `AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.` Then wait.
8. After the owner incorporates the code, rerun tests and report actual results. If a test fails because of implementation, propose a corrected full file and wait.
9. Never modify backend application code to make tests pass. Never delete valid tests. Never weaken security checks.
10. Migrations: explain the schema change and rollback, propose the migration in Markdown, and wait. Do not generate or apply migrations silently.

## 5. Process: frontend

- Frontend changes may be made directly in the IDE.
- Plan first and wait for approval on any page, form, table, hook, or component change. Every frontend plan starts with the source check in section 8a, including `mui-mcp` for any MUI component.
- Write tests and run the build only when asked.
- Every screen needs loading, empty, error, and success states.
- Enforce RBAC in the UI for display only. The backend is the authority.

## 5a. Reuse, DRY, and structure (apply to frontend and backend)

Before creating any file, function, component, serializer, view, or hook:

1. Search the repo for an existing one that does the same job (`Grep`/`Glob` on names, props, and models). If one exists, use it.
2. If an existing one is close but not quite right, extend it (new prop, optional parameter, generic base class, or config) instead of copying it. State the change in the plan.
3. Only create a new file when no existing file can be reused or extended without breaking its current callers. Say why in the plan.
4. Never duplicate logic across files. Two copies of the same logic means one should be a shared helper.

Frontend:
- Pages are thin. A page composes components and hooks; it holds no fetching, formatting, or layout logic that another page could need.
- Follow `docs/engineering/phases/phase-00-development-foundation/phase-00-spec.md`, Part A. Primitives go in `components/` (`Custom*`), composites in `examples/`, layouts in `layouts/`, server-state hooks in `store/hooks/`, API calls in `utils/apis.js`, and schemas in `utils/schema/`. Do not define a component inside a page file if it is or could be reused.
- When data changes, only the component that shows that data re-renders. Keep state as local as possible, pass only what a child needs, and memoise only where a measured re-render problem exists.
- Reuse MUI theme tokens and existing wrapper components instead of inline styles or new one-off styling.

Backend (Django and FastAPI):
- Shared behaviour lives in one place: a base viewset or mixin for common CRUD, a single permission class per rule (tenant, role, object ownership), and one tenant-scoping queryset helper. Views only wire request, permission, serializer, and service together.
- Business logic lives in service modules, not in views or serializers. Serializers validate input and shape output only.
- Folder structure follows `docs/engineering/phases/phase-00-development-foundation/phase-00-spec.md`, Part A and the Amos pack for the framework. Django features are flat apps under `backend/app/`, each with `models.py`, `views.py`, `serializers.py`, `services.py`, and a `tests/` package. FastAPI features are vertical slices under `agents/<agent>/src/modules/` (for example `agents/customer-support-agent/src/modules/`), and shared contracts live in `packages/agent-contracts/`. Do not add a new top-level folder without a plan.
- Duplicate or near-duplicate code in a change is a defect. Refactor to a shared helper in the same change, and keep behaviour and tests unchanged.

## 6. Security rules (apply to every change)

- Tenant isolation is enforced server-side (Django querysets, object permissions, and FastAPI validation of the Django-signed context). Never trust a tenant ID, user ID, or permission supplied by the frontend or by a customer message.
- Every protected operation must check authentication, tenant, role, object ownership, and input validation.
- Critical tests attempt cross-tenant access (list, retrieve, modify, delete, forged IDs, revoked or suspended membership).
- Treat customer messages, uploaded documents, and scraped website content as untrusted. Guard against prompt injection. Keep tool permissions outside the LLM.
- Website ingestion: allowlisted domains only, page/depth/time limits, redirect validation, and block private and internal IP ranges (SSRF).
- No secrets in code, prompts, logs, audit records, or customer responses. Use the secrets manager. Do not commit `.env`.
- Audit records must not store secrets or unnecessary message content.

## 7. Terraform and deployment

- Infrastructure changes require owner review before apply, destroy, import, or state commands. Show the plan and wait.
- Changes that create cloud resources, incur cost, touch production, or change security boundaries need explicit approval.
- Follow the Amos Terraform pack for layout (small `main.tf`, one file per concern). Use the roadmap's `infrastructure/terraform/{modules,aws,gcp}/{dev,test,prod}` structure.
- Deploy flow: `amos-terraform-deploy-planning` (detect, ask platform, recommend, approve, manual steps, then plan and apply).
- Never deploy to production without explicit approval.

## 8. Amos packs and MCP routing

| Need | Source |
|---|---|
| Django/DRF style | `amos-remote` → `AmosDrf` |
| FastAPI/Pydantic style | `amos-remote` → `AmosFastapi` |
| LangGraph / agent graphs | `amos-remote` → `AmosLanggraph` |
| React / Vite / frontend structure | `amos-remote` → `AmosFrontend` |
| MUI components and styling | **Both** `amos-remote` → `AmosMui` **and** `mui-mcp` (current API). Never one without the other. |
| Terraform and deploy | `amos-remote` → `AmosTerraform` |
| Production AI practices | `amos-remote` → `AmosProduction` |
| Library API correctness | Context7 (`resolve-library-id`, then `query-docs`) at the pinned version |
| Infrastructure docs | Terraform MCP |
| Design direction | `AmosFrontend` design inspiration, then Figma MCP if given a frame |
| LangGraph / LangChain API docs | `langgraph-docs-mcp` (`list_doc_sources`, then `fetch_docs`), in addition to `AmosLanggraph` and Context7 |
| GitHub issues, pull requests, branches, reviews | `github` MCP, only when the owner asks (see §9 and §8b) |
| Check the running frontend in a browser | `playwright` MCP, only when the owner asks |
| IDE inspection (symbols, file problems, run configurations) | `pycharm` MCP, when PyCharm is open |
| Web research outside the project's docs and the sources above | `tavily-remote-mcp` (see §8b for what a query may contain) |

Rules:
- Fetch the source index first, then only the files that match the task.
- Never rely on memory for Amos's style.
- Amos packs guide structure. They do not override the PRD, roadmap, or security rules.
- Full-stack features: agree the API contract first (`AmosFrontend` full-stack feature guide), then backend, then frontend.
- If DRF vs FastAPI is unclear for a change, check the project code, then ask.
- Use Context7 for any library API the code calls. Skip it for pure internal logic.
- If a pack suggests a better approach, put it in the plan as a proposal. Do not apply it without approval.

### 8a. Mandatory source check before any proposal or plan

Before writing a proposal, plan, test plan, or implementation for any backend, frontend, AI service, or infrastructure task, do all of the following. Skipping this step is a process defect.

1. **Amos pack for the area.** Call `amos-remote` `list_doc_sources`, then `fetch_docs` on the matching pack's `llms.txt` and on the files that match the task. Packs by area:
   - Django models, views, serializers, auth, settings, tests: `AmosDrf` (include `amos-drf-workflow-tdd.md`, `amos-drf-model-patterns.md`, `amos-drf-auth-permissions.md`, `amos-drf-testing.md`, `amos-drf-recommendations.md`).
   - FastAPI and Pydantic: `AmosFastapi`. LangGraph: `AmosLanggraph`. Production AI: `AmosProduction`.
   - React, Vite, frontend structure: `AmosFrontend`. MUI: `AmosMui`.
   - Terraform and deployment: `AmosTerraform`.
2. **MUI (every MUI task).** Both `AmosMui` and `mui-mcp` (`useMuiDocs` or `fetchDocs`). Neither replaces the other.
3. **Context7 for every library the code calls.** `resolve-library-id`, then `query-docs` at the pinned version from the lockfile or `requirements`. Do not rely on memory for API details.
4. **Record the result in the proposal.** A "Sources consulted" table lists each source, what it says, and whether the proposal adopted it, kept the project's approved choice, or raised it as a recommendation for owner decision.
5. **Recommendations, not silent changes.** If an Amos pack or Context7 suggests a better or newer option, put it in the proposal as a recommendation with cost and risk, and wait. Where an approved project decision (sections 2 and 3, or a phase spec) conflicts with an Amos default, keep the approved decision and say so. If the conflict is open, ask.
6. **If a source is unreachable or silent**, say which one, and follow section 8's fallback rules.

If an MCP is unreachable (`amos-remote` is the hosted endpoint `https://amos-remote-mcp-sr2wyyb7hq-lz.a.run.app/sse`, configured in `.mcp.json` and authorised by `AMOS_REMOTE_TOKEN`), say so and ask whether to continue from the project's own code.
If an MCP is silent on a topic, write in the existing project style, mark the code as new, and ask for big choices (library, auth, data model, platform).

### 8b. MCP servers available and their rules

Project servers, configured in `.mcp.json`:

| Server | Use it for | Needs |
|---|---|---|
| `amos-remote` | Amos packs (`AmosDrf`, `AmosFastapi`, `AmosLanggraph`, `AmosFrontend`, `AmosMui`, `AmosProduction`, `AmosTerraform`) | `AMOS_REMOTE_TOKEN` |
| `context7` | Current library API docs at the pinned version | network |
| `mui-mcp` | Current MUI API (always together with `AmosMui`) | `npx` |
| `langgraph-docs-mcp` | LangGraph and LangChain docs | `uvx` |
| `terraform` | Terraform provider and registry docs | `TFE_TOKEN` |
| `github` | Issues, pull requests, branches, reviews | Docker running, `GITHUB_PERSONAL_ACCESS_TOKEN` |
| `playwright` | Browser checks of the frontend | `npx` |
| `pycharm` | IDE symbols, file problems, run configurations | PyCharm open (MCP port 64342) |
| `tavily-remote-mcp` | Web search and page extraction | `TAVILY_TOKEN`, `npx` |

Available in some sessions from the user's own settings, not from `.mcp.json`: `figma` (design frames), `aws-mcp` (AWS documentation and account queries), and claude.ai connectors (Claude Docs, Gmail, Google Calendar, Google Drive).

Rules:
- Tokens come from environment variables (set with `scripts/set-mcp-env.ps1`). Never write a token value into any file, proposal, log, or message.
- Check the server list before saying a source is unavailable, and use the matching server instead of relying on memory.
- `github`: read freely. Create, comment on, merge, or push only when the owner asks, and follow §9 for commits and branches.
- `terraform` and `aws-mcp`: documentation and read-only lookups only. Any apply, destroy, import, or state command follows §7 and needs owner review.
- `tavily-remote-mcp`: queries leave the machine. Do not put secrets, tenant or customer data, personal details, or private project details in a query.
- `playwright`: only against local or dev environments, never production, and never with real credentials.
- The Claude Docs, Gmail, Google Calendar, and Google Drive connectors are not part of the project workflow. Proposals stay as Markdown files in `docs/engineering/proposals/` (§9). Use these connectors only when the owner asks.
- If a server times out or needs authorisation, say which one and continue by the fallback rules above. Do not retry in a loop, and do not look for a way around an authorisation block.

## 9. Working rules

- Do one task at a time. Stop and explain any architectural problem before continuing.
- Never silently change an approved design.
- Report test and build results exactly as they are. Do not mark work complete without evidence.
- Commit or push only when asked. Branch from `main`. Never commit to `main` directly.
- Proposals go in their own file in `docs/engineering/proposals/` until approved — one file per task (`task-1.04-proposal.md`), and only the open task's file is kept in that folder. After approval, merge into the owning phase file and remove the proposal file from the folder (for Phase 1 scope, `docs/engineering/phases/phase-01-django-project-foundation/PHASE-01.md`, and Phase 1 approved records, `phase-01-spec.md` in the same folder; for Phase 0 foundation conventions, `phase-00-spec.md`).
- Keep `docs/` accurate when work changes them. Task status lives only in `docs/engineering/task-status.md`: update it in the same change that moves a task (roadmap section 14 states).
- Do not add dependencies not listed in the approved stack without approval.

## 10. Commands

- Backend tests (host, Windows): `.\scripts\run-backend-tests.ps1` (loads repo-root `.env`, Compose Postgres on `127.0.0.1:5433`, runs `pytest --cov` from `backend/app/`). Or from `backend/app/` after exporting env: `python -m pytest` / `python -m pytest --cov`.
- Backend lint/format (from `backend/app/`): `python -m ruff check .` · `python -m ruff format --check .` · `python -m ruff format .`
- Docker Compose: `docker compose up -d` · `docker compose up -d postgres` · `docker compose down`. Postgres host port is 5433.
- Frontend test and build: not yet defined.

## 11. Memory

Keep persistent instructions in this `CLAUDE.md` only. Do not create other memory, instruction, or profile files. Exception: if the Amos knowledge folder is being edited at the owner's request, follow the owner's instructions for that folder.
