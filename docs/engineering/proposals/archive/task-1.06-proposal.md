# Task 1.06 — Application module structure (proposal)

Status: **AWAITING PROJECT-OWNER APPROVAL.** No apps are created and no code is written until approval.

Branch: `task/1.06-app-module-structure`, created from `task/1.05-shared-base-model` (commit dc5bd0c). Task 1.05 is not yet merged to `main`, and 1.04 is not merged either, so this branch carries both. See section 9, point O4.

## 1. Scope

Roadmap Task 1.06 (`docs/engineering/Master-Development-Roadmap.md`, section "Task 1.06 — Application module structure"):

> Define the Django applications and their responsibilities. Proposed domain boundaries: `accounts`, `organisations`, `permissions`, `agents`, `knowledge`, `conversations`, `support`, `integrations`, `audit`, `analytics`, `core`. The final app names and boundaries must be reviewed before creation.

This proposal defines the map. It does not create the apps. Creating an app folder, adding it to `INSTALLED_APPS`, or adding a model is a later step, owned by the phase that first needs that app.

## 2. Current repository state (inspected)

| Path | What it is | Note |
|---|---|---|
| `backend/app/core/` | Shared code: `models.py` (BaseModel, SoftDeleteModel), `constants.py`, `database.py`, `exceptions.py`, `pagination.py`, `views.py` (health checks), `tests/` | Already the shared app. Matches the roadmap's `core`. |
| `backend/app/user/` | Custom user model (Task 1.04): `models.py`, `admin.py`, `apps.py`, `migrations/0001_initial.py`, `tests/test_user_model.py` | Identity app. Not in the roadmap's proposed list. |
| `backend/app/app_settings/settings/base.py` | `INSTALLED_APPS` contains `core` and `user` only (plus Django and DRF apps). `AUTH_USER_MODEL = "user.User"` (line 129). `DEFAULT_AUTO_FIELD = BigAutoField` (line 100). | Adding apps means editing `INSTALLED_APPS` only. |
| `backend/app/app_settings/urls.py` | Mounts `health/`, `health/db/`, `api/schema/`. No app URLs yet. | Feature URLs are added per app in its phase. |

Folder layout rule already in the repo (`phase-00-spec.md` Part A): each Django app is a flat folder under `backend/app/` with `models.py`, `views.py`, `urls.py`, `serializers.py`, `permissions.py`, `services.py`, `tasks.py` (only if needed), `signals.py` (only if needed), and a `tests/` package. The existing `user` app follows it.

## 3. Sources consulted (CLAUDE.md section 8a)

| Source | What it says | Effect on this proposal |
|---|---|---|
| `amos-remote` → `list_doc_sources` | AmosDrf, AmosFastapi, AmosFrontend, AmosLanggraph, AmosMobile, AmosMui, AmosProduction, AmosTerraform are available. | Used AmosDrf for Django apps. |
| `amos-remote` → `AmosDrf` `llms.txt` and `amos-drf-overview.md` | Each feature is a Django app with `models.py`, `views.py`, `urls.py`, `serializers.py`, `permissions.py`, `services.py`, optional `tasks.py` and `signals.py`, and `tests/` as a package. Shared abstract `BaseModel` lives in `core/models.py`. Every app mounts under `api/v1/<app>/`. | **Adopted.** Matches the repo's Part A layout. |
| `amos-remote` → `AmosDrf` `amos-drf-new-endpoint-checklist.md` | Step 5 for a new app: create the layout, add to `INSTALLED_APPS`, mount URLs. Step 1 says read the existing app first. | **Adopted** as the order for later per-app work. Not applied here. |
| `amos-remote` → `AmosDrf` `amos-drf-overview.md` (golden rules, routing table) | Fat serializers, thin views, business logic in `services.py`, tests for every model, serializer, view, service. | **Adopted** as the rule each app must follow. |
| Context7 → `/django/django` (Django 5.2 docs, source `docs/ref/applications.md`) | `AppConfig.name` must be unique. `AppConfig.label` defaults to the last component of `name` and must be unique across the project. Changing `label` after migrations are applied breaks migration dependencies. | **Adopted.** This is why the `user` app name cannot be changed later without a migration cost (see O1). |
| Project: `CLAUDE.md` section 5a | Create a new file only when nothing existing can be reused. Do not add a top-level folder without a plan. Django features are flat apps under `backend/app/`. | **Adopted.** No new top-level folder is proposed. |
| Project: `Master-Development-Roadmap.md` Task 1.06 | Proposed boundaries are a list to review, not a final decision. | **Kept as proposed, with the changes in section 4 raised for decision.** |

Recommendations raised, not applied:

- **R1 — Rename `user` to `accounts`.** Cost: `AUTH_USER_MODEL` change and a migration rename of an app already migrated (Task 1.04). Risk: migration history must be rewritten, which is hard to reverse once a database is shared. Recommendation: **do not rename**. Keep `user` as the identity app. See O1.

## 4. Proposed application map

Each row is a proposed Django app. "Created in" is the phase that first needs it, so no empty app is created now.

| App | Responsibility | Owns (models, when built) | Created in |
|---|---|---|---|
| `core` | Shared abstract bases, shared helpers, health checks, exceptions, pagination. No domain models. | `BaseModel`, `SoftDeleteModel` (exists) | 1.01–1.05 (exists) |
| `user` | Custom user identity: login by email, password, active and staff flags, public UUID. Replaces the roadmap's `accounts` for identity (see O1). | `User` (exists, 1.04) | 1.04 (exists) |
| `organisations` | Tenants (organisations) and memberships. The tenant boundary for all business data. | `Organisation`, `Membership` | Phase 3 (Task 3.x) |
| `permissions` | Roles and permission checks: one permission class per rule (tenant, role, object ownership). No models unless roles are stored. | Roles, if stored | Phase 3 |
| `accounts` | Account-level features beyond identity: sign-in provider links (Task 1.09 Google `SocialAccount`), sessions. Not the user model. | `SocialAccount` | Phase 1.09 / Phase 2 (owner to confirm) |
| `agents` | Agent definitions, configuration, and status per organisation. | `Agent` | Phase 4 |
| `knowledge` | Knowledge sources and documents (metadata only; retrieval lives in the AI service). | `KnowledgeSource`, `Document` metadata | Phase 7 |
| `conversations` | Customer conversations and messages, with message content handled as untrusted data. | `Conversation`, `Message` | Phase 9 |
| `support` | Human escalation queue and handoff state. | `Escalation` | Phase 9 |
| `integrations` | Connectors to e-commerce platforms and other external systems. Read-only tools first. | `Integration` | Phase 8 |
| `audit` | Append-only audit records. No secrets, no unnecessary message content. | `AuditEvent` | Task 1.06 defines the app; first events with the first writer (Phase 2 sign-in events) |
| `analytics` | Aggregated reporting over other apps' data. No primary writes. | Aggregates, if stored | Phase 11 |

Dependency rule (proposed): apps depend on `core` and on `user` only. `organisations` is the tenant key every domain app references. Domain apps (`agents`, `knowledge`, `conversations`, `support`, `integrations`) must not import each other's models directly; they use the owning app's service function. `audit` and `analytics` are read-or-append sinks and must not be imported by domain apps' models.

Note on the roadmap list: the roadmap's `audit` is an app, so Task 1.05's note that "audit belongs to the `audit` app" stays valid.

## 5. Files (exact paths)

This task creates **no application files**. The only file written in the approval step is the map itself, which is this document.

When approved, the following change is made in the implementation step (owner incorporates it, or the agent writes it only after approval):

- `docs/engineering/phases/phase-01-django-project-foundation/PHASE-01.md`: replace the 1.06 text with the approved map (section 4) as the approved record.
- `docs/engineering/task-status.md`: update row 1.06 in the same change.
- `backend/app/core/tests/test_app_structure.py`: new test file (the only backend file I may create directly, CLAUDE.md section 4 step 4). Content in section 7.

No change to `backend/app/app_settings/settings/base.py` in this task. `INSTALLED_APPS` is unchanged because no new app is created.

## 6. Database and security impact

- **Database:** none. No new models, no migrations.
- **Security:** none directly. The map does set a boundary rule that matters for security: domain apps must not import each other's models, so tenant checks live in the owning app's service. `audit` is the only sink for sign-in and sensitive events; it must never store secrets or message content (CLAUDE.md section 6).

## 7. Test plan (red state)

Test file: `backend/app/core/tests/test_app_structure.py` (to be written after approval; it is written first, then run).

| Test | Expected result today | Why |
|---|---|---|
| `test_installed_apps_contains_only_approved_apps` | Pass (only `core`, `user` are project apps) | Guards against an unapproved app being added. |
| `test_every_approved_app_has_responsibility_doc` | Fails until the map is in `PHASE-01.md` | Forces the map to be recorded. |
| `test_no_domain_app_imports_another_domain_apps_models` | Pass (no domain apps yet) | Static import check of app folders, so the boundary rule is enforced once apps exist. |
| `test_audit_app_has_no_secret_fields` | Skipped until `audit` exists | Keeps secrets out of audit records (CLAUDE.md section 6). |

Expected: 2 to 3 pass, 1 to 2 skipped with reasons. Real counts will be reported after the owner's approval and the test run.

## 8. Test mapping

| Requirement (roadmap 1.06) | Test |
|---|---|
| Apps and responsibilities defined | `test_every_approved_app_has_responsibility_doc` |
| Final boundaries reviewed before creation | This approval step (no app is created before it) |
| No unapproved apps | `test_installed_apps_contains_only_approved_apps` |
| Domain boundary | `test_no_domain_app_imports_another_domain_apps_models` |
| Audit does not store secrets | `test_audit_app_has_no_secret_fields` |

## 9. Open decisions for the owner

- **O1 — `user` vs `accounts` (blocking).** The roadmap lists `accounts` for identity. The repo already has `user` (1.04) with `AUTH_USER_MODEL = "user.User"`. Recommendation: keep `user` for identity and use `accounts` only for sign-in provider links and sessions (section 4). Option B: rename to `accounts` now (migration rewrite, risky once shared). Please choose.
- **O2 — Create folders now or per phase.** Recommendation: per phase (section 4 last column). Option B: create empty app skeletons now. Empty skeletons are harmless but add files that are not tested.
- **O3 — `permissions` as an app.** Recommendation: keep it as an app for permission classes and role definitions, with no models until Phase 3. Option B: fold it into `organisations`.
- **O4 — Branch base.** This branch sits on the unmerged 1.05 branch and, through it, 1.04. Recommendation: merge 1.04 and 1.05 to `main` first, then rebase 1.06 onto `main`.

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
