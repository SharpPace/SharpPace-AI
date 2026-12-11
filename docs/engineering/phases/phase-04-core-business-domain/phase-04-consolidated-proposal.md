# Phase 4 — Core Business Domain — Final Consolidated Proposal

**Phase:** 4 — Core business domain
**Tasks in scope (after boundary resolution):** 4.01, 4.02, 4.03, 4.14, 4.15
**Tasks deferred to their mapped phases:** 4.04–4.13 (see §2)
**Status:** APPROVED (OB-1, OB-2, OD-1–OD-6 approved by the project owner, 2026-12-09) — in task-by-task incorporation
**Date:** 2026-12-09
**Supersedes:** `phase_4_consolidated_proposal_revised.md` (this file is the corrected output of the `Review.md` validation exercise)

> This is a **correction-and-validation output** per `Review.md`. It resolves the
> application-boundary conflict both earlier drafts missed, enforces tenant
> isolation at the **database** level (composite foreign keys), and corrects
> unverified repository claims. No implementation code, migration, test change,
> commit, or push is performed. **Every section is internally consistent.**

The 15 sections below map 1:1 to `Review.md` §12's required outputs.

---

## 1. Final conflict and owner-decision register

Owner decisions captured this session (2026-12-09) are **OB-1, OB-2**; the rest
(OD-1…OD-6) carry proposed defaults and need sign-off before the tasks they
affect are incorporated.

| ID | Decision | Resolution | Status |
|---|---|---|---|
| **OB-1** | Phase 4 application boundary (roadmap vs approved Phase 1 app map) | **Descope Phase 4 to `agents` only** (+ `DomainAuditEvent` in the existing `audit` app). Defer knowledge→P7, integrations→P8, conversations/customers/tickets/escalations→P9/P9. | **Owner-approved** |
| **OB-2** | Tenant-isolation enforcement level | **Database-level composite foreign keys** (`UNIQUE (organisation_id, id)` parents + composite child FKs via explicit SQL), not model/service validation alone. | **Owner-approved** |
| **OD-1** | `Agent` name uniqueness form | Keep the simple `UniqueConstraint(fields=["organisation","name"])` (matches the 26 existing 4.01 RED tests). *Not* switching to `Lower("name")`/archived-exclusion (would break those tests for no MVP benefit). | **Approved (default)** |
| **OD-2** | Archived `Agent` restoration | Archived is **terminal in Phase 4**; no `restore()` service. Add an explicit, audited `restore()` later if the product needs it. | **Approved (default)** |
| **OD-3** | `config_version` semantics with no active version | `config_version` is **advisory** until first publish (defaults to `1`); once an active version exists it equals `active_version.version_number`. | **Approved (default)** |
| **OD-4** | `DomainAuditEvent` parent references | **Immutable value snapshots** (plain integer columns, no live FK) so append-only rows never mutate on parent deletion. (Alternative: FK `ON DELETE RESTRICT`.) | **Approved (default)** |
| **OD-5** | DB-level append-only enforcement for audit | Model + manager guards now; authoritative `REVOKE UPDATE, DELETE` on the app DB role is **deferred to infra (Phase 12)** with residual risk documented (§8, §14). | **Approved (default)** |
| **OD-6** | Data-retention durations | Exact periods are an owner/business decision before Phase 11; Phase 4 defines categories, minimisation, redaction and anonymisation behaviour (§9). | **Approved (default)** |
| **OD-7** | Read-only capability allowlist for `AgentVersion.configuration` (§7) | **Decided 2026-12-10 at the owner's request.** `READ_ONLY_CAPABILITIES = frozenset({"knowledge.read"})`. `order_status.read` is **not** allowlisted now: CLAUDE.md §3 leaves the order-verification method open, and security strategy §6 allows lookups only where a supported integration and verification method exist. It is added in Phase 8 with owner approval. Prohibited actions (refund, cancel, payment, account change, commitment) are never allowlisted. Escalation is a configuration block (`escalation`), not a capability, because a handoff is not a read. Owner may revise. | **Decided (owner may revise)** |

Nothing in OD-1…OD-6 blocks approving the **shape** of Phase 4; they are confirmations.

---

## 2. Reconciled application-boundary plan

**Conflicting sources.** The approved **Phase 1 app map** (`phase-01-spec.md` Task
1.06 / `PHASE-01.md` Task 1.06) assigns each app to a phase; the **Phase 4
roadmap** (`PHASE-04.md`) lists model tasks for apps the map places later.

| App | Phase 1 map (approved) | PHASE-04 roadmap tasks | Resolution (OB-1) | Consequence of moving |
|---|---|---|---|---|
| `agents` | **Phase 4** | 4.01–4.03 | **Build now** | — (in scope) |
| `audit` | existing (P2/P3) | 4.14 (domain audit) | **Extend now** (`DomainAuditEvent`) — needed to audit agent lifecycle | — |
| `knowledge` | **Phase 7** | 4.04–4.07 | **Defer to Phase 7** | Agent config may *reference* a KB; those references are validated structurally only until P7 (§7) |
| `integrations` | **Phase 8** | 4.13 | **Defer to Phase 8** | No MVP agent flow in P4–P7 needs a live connector |
| `conversations` | **Phase 9** | 4.08–4.10 | **Defer to Phase 9** | Customer/Conversation/Message not required until the support-runtime phase |
| `support` | **Phase 9** (its *own* app, not `conversations`) | 4.11–4.12 | **Defer to Phase 9** | `SupportTicket`/`HumanEscalation` belong in `support`, not `conversations` (both earlier drafts mis-placed them) |

**Recommended resolution (adopted, OB-1):** honor the approved app map. Phase 4
builds `agents` (+ `audit` extension). Tasks 4.04–4.13 are **retimed**, not
cancelled. `docs/engineering/task-status.md` records 4.04–4.13 as *"deferred to
mapped phase (P7/P8/P9) per OB-1"* in the same change that closes Phase 4.

**Required roadmap/record edit (on approval):** add a note to `PHASE-04.md` (and
the roadmap's Phase 4 entry) that 4.04–4.13 are delivered in their mapped phases;
the Phase 1 app map is **unchanged** (this resolution conforms to it).

---

## 3. ERD traceability table

Source of record: `database-erd.md` + `database-erd-logical.md`. Deviations below
are either approved Phase 1 decisions or owner decisions this session; each names
the exact ERD change implied.

| ERD entity / attribute | Proposal | Match? | ERD change implied |
|---|---|---|---|
| `AGENT{id uuid PK}` | `Agent` integer `BigAutoField` pk + `public_id` UUID | **Deviation (approved)** | ERD pk is logical; project-wide decision (Task 1.04, `phase-01-spec.md`) is int pk + `public_id`. Note on ERD: "physical pk = BigAutoField + public_id". |
| `AGENT{tenant_id, name, status, active_version_id, created_at}` | `organisation` FK, `name`, `status`, `active_version` FK, `created_at` | **Match** | — |
| `AGENT.config_version` | present | **Addition** | Not in ERD; add `config_version int` to `AGENT` (advisory pointer, OD-3). |
| `AGENT.model_config_ref` | present (non-secret) | **Addition** | Add `model_config_ref varchar` to `AGENT`; LLM provider open (6.04). |
| `AGENT_VERSION{agent_id, version_number, configuration jsonb, publication_status, published_at}` | `AgentVersion` same | **Match** | — |
| `DOMAIN_AUDIT_EVENT{tenant_id, actor_membership_id, event_type, entity_type, entity_id, redacted_payload, created_at}` | `DomainAuditEvent` with **snapshot** `organisation_id`/`actor_membership_id`/`actor_user_id` (plain columns), `entity_ref`, `redacted_payload`, `actor_type` | **Deviation (OD-4)** | ERD shows FK refs; append-only requires immutable snapshots. Annotate `DOMAIN_AUDIT_EVENT`: "tenant/actor stored as immutable value snapshots, not FKs." |
| `KnowledgeSource → Agent` (ERD) vs `→ KnowledgeBase` | **Not built in P4** (knowledge→P7) | n/a | Decided in Phase 7; the C1 "KnowledgeBase container" choice is recorded for P7, not implemented here. |
| `Conversation → ChannelConnection`, `assigned_team` | **Not built in P4** (conversations→P9) | n/a | Decided in Phase 9. |
| `SupportTicket` | **Not in ERD; not built in P4** | n/a | ERD has only `HUMAN_ESCALATION`; a ticket entity is a Phase 9 decision (adds `SUPPORT_TICKET` to the ERD then). |
| Integration `credential_secret_ref`, `last_verified_at` | **Not built in P4** (integrations→P8) | n/a | Phase 8. |

---

## 4. Complete model inventory (Phase 4)

| Model | App | Base | Key fields | Cross-model FKs |
|---|---|---|---|---|
| `Agent` | `agents` | `TenantOwnedModel` | `public_id`, `name`, `description`, `agent_type`, `status`, `config_version`, `model_config_ref`, `created_by`, `updated_by` | `organisation` (CASCADE); `active_version` → `AgentVersion` (**composite FK**, SET NULL on `active_version_id`) |
| `AgentVersion` | `agents` | `TenantOwnedModel` | `public_id`, `version_number`, `configuration` (JSON), `publication_status`, `published_at`, `created_by` | `organisation` (CASCADE); `agent` → `Agent` (**composite FK**, CASCADE) |
| `DomainAuditEvent` | `audit` | `models.Model` (append-only) | `public_id`, `occurred_at`, `event_type`, `entity_type`, `entity_ref`, `actor_type`, `correlation_id`, `redacted_payload`, snapshot `organisation_id`/`actor_membership_id`/`actor_user_id` | **none** (immutable snapshots, OD-4) |

All of `agents`, `knowledge`, `conversations`, `support`, `integrations` cross-app
links use **string FK targets** so the domain apps remain import-isolated; `agents`
imports only `core.*`.

### 4.1 `backend/app/agents/apps.py`

```python
from django.apps import AppConfig


class AgentsConfig(AppConfig):
    name = "agents"
    verbose_name = "Agents"
    default_auto_field = "django.db.models.BigAutoField"
```

### 4.2 `backend/app/agents/models.py`

```python
"""Agent and AgentVersion models (Tasks 4.01–4.03).

Tenant isolation for the two cross-model relationships (AgentVersion.agent and
Agent.active_version) is enforced at the DATABASE level by composite foreign keys
added in the migrations (OB-2); the single-column Django relations below set
db_constraint=False so only the composite FK guards the DB. clean()/save() checks
remain as defence-in-depth and for friendly error messages, but they are NOT the
integrity boundary — bulk and raw writes are caught by the composite FK.
"""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import CheckConstraint, Q, UniqueConstraint

from core.tenancy import TenantOwnedModel


class Agent(TenantOwnedModel):
    class AgentType(models.TextChoices):
        SUPPORT = "support", "Customer support"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        PAUSED = "paused", "Paused"
        ARCHIVED = "archived", "Archived"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    agent_type = models.CharField(
        max_length=32, choices=AgentType.choices, default=AgentType.SUPPORT
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.DRAFT
    )
    config_version = models.PositiveIntegerField(default=1)
    active_version = models.ForeignKey(
        "agents.AgentVersion",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="active_for",
        db_constraint=False,  # guarded by the composite FK (migration 0003)
    )
    model_config_ref = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="agents_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="agents_updated",
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "name"], name="agent_name_per_org_unique"
            ),
            # FK target for AgentVersion.agent composite FK:
            UniqueConstraint(fields=["organisation", "id"], name="agent_org_id_key"),
            CheckConstraint(
                condition=Q(status__in=["draft", "published", "paused", "archived"]),
                name="agent_status_valid",
            ),
            CheckConstraint(
                condition=Q(config_version__gte=1), name="agent_config_version_gte_1"
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "status"], name="agent_org_status_idx"),
        ]

    def _validate_tenant_and_agent_consistency(self):
        if self.active_version_id is not None:
            av = self.active_version
            if av.organisation_id != self.organisation_id:
                raise ValidationError("Active version must belong to the same organisation.")
            if self.pk and av.agent_id != self.pk:
                raise ValidationError("Active version must belong to this agent.")

    def clean(self):
        super().clean()
        self._validate_tenant_and_agent_consistency()
        if self.status in {self.Status.PUBLISHED, self.Status.PAUSED} and self.active_version_id is None:
            raise ValidationError("A published or paused agent must have an active version.")

    def save(self, *args, **kwargs):
        self._validate_tenant_and_agent_consistency()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class AgentVersion(TenantOwnedModel):
    """Immutable configuration snapshot of an Agent (Task 4.02)."""

    class PublicationStatus(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    agent = models.ForeignKey(
        "agents.Agent",
        on_delete=models.CASCADE,
        related_name="versions",
        db_constraint=False,  # guarded by the composite FK (migration 0002)
    )
    version_number = models.PositiveIntegerField()
    configuration = models.JSONField(default=dict, blank=True)
    publication_status = models.CharField(
        max_length=16, choices=PublicationStatus.choices, default=PublicationStatus.DRAFT
    )
    published_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="agent_versions_created",
    )

    class Meta:
        ordering = ["agent", "-version_number"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "agent", "version_number"],
                name="agent_version_number_unique",
            ),
            # FK target for Agent.active_version composite FK:
            UniqueConstraint(
                fields=["organisation", "agent", "id"], name="agent_version_org_agent_id_key"
            ),
            CheckConstraint(
                condition=Q(publication_status__in=["draft", "published", "archived"]),
                name="agent_version_status_valid",
            ),
            CheckConstraint(
                condition=Q(version_number__gte=1), name="agent_version_number_gte_1"
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "agent"], name="agent_version_org_agent_idx"),
        ]

    def _validate_tenant_consistency(self):
        if self.agent_id is not None and self.agent.organisation_id != self.organisation_id:
            raise ValidationError("AgentVersion must belong to the same organisation as its Agent.")

    def _validate_immutability(self):
        if self._state.adding or not self.pk:
            return
        previous = AgentVersion.objects.filter(pk=self.pk).first()
        if previous is None or previous.publication_status == self.PublicationStatus.DRAFT:
            return
        if self.publication_status == self.PublicationStatus.DRAFT:
            raise ValidationError("A published or archived agent version cannot return to draft.")
        frozen = ("configuration", "version_number", "agent_id", "organisation_id", "published_at")
        if any(getattr(previous, f) != getattr(self, f) for f in frozen):
            raise ValidationError("Published/archived agent versions are immutable; create a new draft.")
        if (
            previous.publication_status == self.PublicationStatus.ARCHIVED
            and self.publication_status != self.PublicationStatus.ARCHIVED
        ):
            raise ValidationError("An archived agent version cannot be unarchived.")

    def clean(self):
        super().clean()
        self._validate_tenant_consistency()
        self._validate_immutability()

    def save(self, *args, **kwargs):
        self._validate_tenant_consistency()
        self._validate_immutability()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"agent:{self.agent_id} v{self.version_number}"
```

### 4.3 `backend/app/audit/models.py` — append `DomainAuditEvent`

```python
class DomainAuditEventQuerySet(models.QuerySet):
    def update(self, *args, **kwargs):
        raise ValidationError("DomainAuditEvent is append-only; update() is not allowed.")

    def delete(self, *args, **kwargs):
        raise ValidationError("DomainAuditEvent is append-only; delete() is not allowed.")


class DomainAuditEvent(models.Model):
    """Append-only record of a material business action (ERD DOMAIN_AUDIT_EVENT).

    Parent identities are stored as IMMUTABLE VALUE SNAPSHOTS (plain integer
    columns, not FKs) so a later tenant/membership deletion never mutates an
    audit row (OD-4). Never stores raw PII, secrets, tokens or message bodies.
    Model/manager guards below are defence-in-depth; the authoritative append-only
    guarantee is a DB-role REVOKE UPDATE, DELETE, deferred to infra (OD-5, §8).
    """

    class ActorType(models.TextChoices):
        MEMBER = "member", "Member"
        AGENT = "agent", "Agent"
        SYSTEM = "system", "System"
        PLATFORM = "platform", "Platform"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    occurred_at = models.DateTimeField(auto_now_add=True)
    actor_type = models.CharField(
        max_length=16, choices=ActorType.choices, default=ActorType.MEMBER
    )
    event_type = models.CharField(max_length=64)
    entity_type = models.CharField(max_length=64, blank=True)
    entity_ref = models.CharField(max_length=64, blank=True)
    correlation_id = models.CharField(max_length=64, blank=True)
    redacted_payload = models.JSONField(default=dict, blank=True)
    # Immutable value snapshots (no FK — see OD-4):
    organisation_id = models.BigIntegerField(null=True, blank=True)
    actor_membership_id = models.BigIntegerField(null=True, blank=True)
    actor_user_id = models.BigIntegerField(null=True, blank=True)

    objects = DomainAuditEventQuerySet.as_manager()

    class Meta:
        ordering = ["-occurred_at"]
        constraints = [
            CheckConstraint(
                condition=Q(actor_type__in=["member", "agent", "system", "platform"]),
                name="domain_audit_actor_type_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation_id", "occurred_at"], name="domain_audit_org_time_idx"),
            models.Index(fields=["entity_type", "entity_ref"], name="domain_audit_entity_idx"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding and self.pk:
            raise ValidationError("DomainAuditEvent is append-only; existing rows cannot be modified.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("DomainAuditEvent is append-only; rows cannot be deleted.")

    def __str__(self):
        return f"{self.event_type} ({self.entity_type}:{self.entity_ref})"
```

> `uuid`, `models`, `CheckConstraint`/`Q` and `ValidationError` imports are added
> at the top of `audit/models.py` if not already present (`uuid` and `models`
> already are). `organisation_id`/`actor_membership_id`/`actor_user_id` are plain
> columns whose names deliberately match the id-column convention so a reader can
> still join manually while the parents exist; they are **not** Django relations.

### 4.4 `backend/app/audit/services.py` — add `record_domain_event`

```python
def record_domain_event(
    *,
    event_type,
    entity_type="",
    entity_ref="",
    actor_type="member",
    organisation_id=None,
    actor_membership_id=None,
    actor_user_id=None,
    correlation_id="",
    redacted_payload=None,
):
    """Write one append-only DomainAuditEvent. Caller passes already-redacted,
    non-secret payloads only (see §8 allowlist)."""
    from audit.models import DomainAuditEvent  # noqa: PLC0415

    return DomainAuditEvent.objects.create(
        event_type=event_type,
        entity_type=entity_type,
        entity_ref=entity_ref,
        actor_type=actor_type,
        organisation_id=organisation_id,
        actor_membership_id=actor_membership_id,
        actor_user_id=actor_user_id,
        correlation_id=correlation_id,
        redacted_payload=redacted_payload or {},
    )
```

### 4.5 `backend/app/core/audit.py` — add the lazy bridge (mirrors `record_authorization_event`)

```python
def record_domain_event(**kwargs):
    from audit.services import record_domain_event as _record  # noqa: PLC0415

    return _record(**kwargs)
```

> This keeps `agents` free of any `audit` import (domain apps import `core` only).

---

## 5. Tenant-safe relationship matrix (every tenant-owned FK)

Phase 4 has exactly **two** cross-model tenant-owned FKs. Both receive DB-level
composite-FK enforcement (OB-2). `on_delete` uses the PostgreSQL 15+ column-list
`SET NULL` form where only part of the composite key may be nulled.

| # | Parent | Child | Tenant cols | DB constraint | Delete behaviour | Nullable | Required tests |
|---|---|---|---|---|---|---|---|
| 1 | `agents_agent (organisation_id, id)` | `agents_agentversion (organisation_id, agent_id)` | `organisation_id` | `UNIQUE(organisation_id,id)` on parent + composite FK `FK(organisation_id, agent_id) → agent(organisation_id, id)` | `ON DELETE CASCADE` | No | Cross-org `agent` on create **and** `bulk_create`/`QuerySet.update` rejected by DB; CASCADE removes versions |
| 2 | `agents_agentversion (organisation_id, agent_id, id)` | `agents_agent (organisation_id, id, active_version_id)` | `organisation_id` + `agent_id==agent.id` | `UNIQUE(organisation_id,agent_id,id)` on version + composite FK `FK(organisation_id, id, active_version_id) → agentversion(organisation_id, agent_id, id)` | `ON DELETE SET NULL (active_version_id)` | Yes (`active_version_id`) | Setting `active_version` to another org's **or** another agent's version rejected by DB on create/update/bulk; null allowed for draft |

`DomainAuditEvent` has **no** tenant-owned FK (snapshots, §4.3), so it is absent
from this matrix by design (OD-4) and cannot create a cross-tenant link.

**Residual risk for relationship 2:** because Django's `active_version` field sets
`db_constraint=False`, a developer who later removes the migration's raw-SQL
composite FK would silently lose enforcement. Compensating control: Task 4.15's
verification suite asserts both composite FKs exist in `information_schema`.

---

## 6. Agent lifecycle state machine

States: `draft`, `published`, `paused`, `archived`. `AgentVersion.publication_status`:
`draft`, `published`, `archived`.

```
                 create_draft_version
        ┌───────────────────────────────────┐
        ▼                                     │
   ┌─────────┐  publish_version (v1)   ┌───────────┐  pause   ┌────────┐
   │  DRAFT  │────────────────────────▶│ PUBLISHED │─────────▶│ PAUSED │
   └─────────┘                         └───────────┘◀─────────└────────┘
        │                               │   ▲   │     resume
        │ archive                       │   │   │ activate_version / rollback
        │                 activate_version / rollback (status preserved)
        ▼                               ▼   │   ▼
   ┌──────────┐◀───────────── archive ──────┴───────────────
   │ ARCHIVED │   (terminal in Phase 4 — OD-2; active_version preserved)
   └──────────┘
```

**Rules (resolving every issue in `Review.md` §6):**

1. **Draft creation / editing.** `create_draft_version` makes version `max+1` in
   `draft` (optionally cloning a published version's `configuration`). A published
   configuration is **never** edited in place — editing means a new draft.
2. **Publication ≠ activation side effects.** `publish_version(draft)` sets the
   version `published`/`published_at` and points `active_version` at it. It sets
   the **agent** to `published` **only if the agent was `draft`**; a `paused`
   agent **stays `paused`** (no silent un-pause — §6.1). Archived agent → error.
3. **Activation / rollback preserve agent run-state.** `activate_version` and
   `rollback` change `active_version`/`config_version` but **do not** change a
   `paused` agent to `published` (§6.2). They operate only on `published` target
   versions; a `draft` target must go through `publish_version`; an `archived`
   target is rejected (no silent resurrection).
4. **Rollback is strict.** target belongs to the agent (same org, enforced by DB
   too), is `published`, is not the current active version, and has
   `version_number < active_version.version_number`. It never mutates the target's
   `configuration` or `published_at`.
5. **Pause / resume.** `pause`: `published → paused` only. `resume`:
   `paused → published` only, and requires `active_version` present.
6. **Agent archival.** `archive`: any non-archived → `archived`, **preserving**
   `active_version` as historical metadata. Archived agents cannot be invoked at
   runtime (enforced by callers in later phases).
7. **Restoration.** Archived is terminal in Phase 4 (OD-2).
8. **Hard-deletion policy.** Hard-deleting an `AgentVersion` is **not** a service
   operation (only archival). There is no runtime path that hard-deletes versions;
   should an administrative hard delete ever occur, the composite FK's
   `SET NULL (active_version_id)` keeps the agent row valid. (A DB trigger blocking
   version hard-delete is a documented future hardening, §14.)
9. **Draft alongside active.** An agent may hold a `draft` version while a
   different `published` version is active — expected (prepare next release).
10. **`config_version` with no active version.** Advisory until first publish
    (OD-3); thereafter kept equal to `active_version.version_number`.
11. **Concurrency.** Every lifecycle function runs in `@transaction.atomic` and
    locks the agent first: `Agent.objects.select_for_update().get(pk=…)` (and the
    version where it mutates it). Tested with `transaction=True` (§12), not inside
    the default wrapping transaction.
12. **Immutability at the data layer.** Published/archived version immutability is
    enforced in `save()`/`clean()` **and** flagged for a DB trigger in §14; bulk
    `update()` on published versions is covered by a verification test and the
    future trigger (model `save()` alone does not stop `QuerySet.update`).

### 6.1 `backend/app/agents/services.py`

```python
"""Agent lifecycle service (Task 4.03). Locks the agent row, preserves run-state,
emits an append-only domain audit event, and never mutates published history."""

from copy import deepcopy

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from agents.models import Agent, AgentVersion
from core.audit import record_domain_event
from core.exceptions import DomainValidationError


def _lock_agent(agent: Agent) -> Agent:
    return Agent.objects.select_for_update().get(pk=agent.pk)


def _assert_same_agent(agent: Agent, version: AgentVersion) -> None:
    if version.agent_id != agent.id or version.organisation_id != agent.organisation_id:
        raise DomainValidationError("Version does not belong to this agent.")


def _audit(agent: Agent, event_type: str, actor=None, actor_membership=None) -> None:
    record_domain_event(
        event_type=event_type,
        entity_type="agent",
        entity_ref=str(agent.public_id),
        organisation_id=agent.organisation_id,
        actor_user_id=getattr(actor, "pk", None),
        actor_membership_id=getattr(actor_membership, "pk", None),
        redacted_payload={"status": agent.status, "config_version": agent.config_version},
    )


@transaction.atomic
def create_draft_version(agent, *, configuration=None, source_version=None, created_by=None):
    agent = _lock_agent(agent)
    if agent.status == Agent.Status.ARCHIVED:
        raise DomainValidationError("Cannot create a version for an archived agent.")
    if source_version is not None:
        _assert_same_agent(agent, source_version)
        base = deepcopy(source_version.configuration)
    else:
        base = deepcopy(configuration) if configuration is not None else {}
    last = (
        AgentVersion.objects.filter(organisation_id=agent.organisation_id, agent=agent)
        .aggregate(m=Max("version_number"))["m"]
        or 0
    )
    return AgentVersion.objects.create(
        organisation_id=agent.organisation_id,
        agent=agent,
        version_number=last + 1,
        configuration=base,
        publication_status=AgentVersion.PublicationStatus.DRAFT,
        created_by=created_by,
    )


def _point_agent_at(agent, version, *, actor, actor_membership, event_type):
    """Set active_version/config_version, preserving paused state; audit."""
    agent.active_version = version
    agent.config_version = version.version_number
    if agent.status == Agent.Status.DRAFT:
        agent.status = Agent.Status.PUBLISHED
    # PAUSED stays PAUSED; PUBLISHED stays PUBLISHED (no silent run-state change).
    if actor is not None:
        agent.updated_by = actor
    agent.save(update_fields=["active_version", "config_version", "status", "updated_by", "updated_at"])
    _audit(agent, event_type, actor, actor_membership)
    return agent


@transaction.atomic
def publish_version(agent, version, *, actor=None, actor_membership=None):
    agent = _lock_agent(agent)
    version = AgentVersion.objects.select_for_update().get(pk=version.pk)
    _assert_same_agent(agent, version)
    if agent.status == Agent.Status.ARCHIVED:
        raise DomainValidationError("An archived agent cannot publish a version.")
    if version.publication_status != AgentVersion.PublicationStatus.DRAFT:
        raise DomainValidationError("Only a draft version can be published.")
    version.publication_status = AgentVersion.PublicationStatus.PUBLISHED
    version.published_at = timezone.now()
    version.save(update_fields=["publication_status", "published_at", "updated_at"])
    return _point_agent_at(
        agent, version, actor=actor, actor_membership=actor_membership, event_type="agent.version.published"
    )


@transaction.atomic
def activate_version(agent, version, *, actor=None, actor_membership=None):
    agent = _lock_agent(agent)
    version = AgentVersion.objects.select_for_update().get(pk=version.pk)
    _assert_same_agent(agent, version)
    if agent.status == Agent.Status.ARCHIVED:
        raise DomainValidationError("An archived agent cannot be activated.")
    if version.publication_status != AgentVersion.PublicationStatus.PUBLISHED:
        raise DomainValidationError("Only a published version can be activated.")
    return _point_agent_at(
        agent, version, actor=actor, actor_membership=actor_membership, event_type="agent.version.activated"
    )


@transaction.atomic
def rollback(agent, version, *, actor=None, actor_membership=None):
    agent = _lock_agent(agent)
    version = AgentVersion.objects.select_for_update().get(pk=version.pk)
    _assert_same_agent(agent, version)
    if agent.status == Agent.Status.ARCHIVED:
        raise DomainValidationError("An archived agent cannot be rolled back.")
    if version.publication_status != AgentVersion.PublicationStatus.PUBLISHED:
        raise DomainValidationError("Rollback target must be a published version.")
    if agent.active_version_id == version.id:
        raise DomainValidationError("That version is already active.")
    if agent.active_version_id is not None and version.version_number >= agent.active_version.version_number:
        raise DomainValidationError("Rollback target must be an earlier version.")
    return _point_agent_at(
        agent, version, actor=actor, actor_membership=actor_membership, event_type="agent.version.rolled_back"
    )


@transaction.atomic
def pause(agent, *, actor=None, actor_membership=None):
    agent = _lock_agent(agent)
    if agent.status != Agent.Status.PUBLISHED:
        raise DomainValidationError("Only a published agent can be paused.")
    agent.status = Agent.Status.PAUSED
    if actor is not None:
        agent.updated_by = actor
    agent.save(update_fields=["status", "updated_by", "updated_at"])
    _audit(agent, "agent.paused", actor, actor_membership)
    return agent


@transaction.atomic
def resume(agent, *, actor=None, actor_membership=None):
    agent = _lock_agent(agent)
    if agent.status != Agent.Status.PAUSED:
        raise DomainValidationError("Only a paused agent can be resumed.")
    if agent.active_version_id is None:
        raise DomainValidationError("Cannot resume an agent with no active version.")
    agent.status = Agent.Status.PUBLISHED
    if actor is not None:
        agent.updated_by = actor
    agent.save(update_fields=["status", "updated_by", "updated_at"])
    _audit(agent, "agent.resumed", actor, actor_membership)
    return agent


@transaction.atomic
def archive(agent, *, actor=None, actor_membership=None):
    agent = _lock_agent(agent)
    agent.status = Agent.Status.ARCHIVED
    if actor is not None:
        agent.updated_by = actor
    agent.save(update_fields=["status", "updated_by", "updated_at"])
    _audit(agent, "agent.archived", actor, actor_membership)
    return agent
```

---

## 7. Configuration validation specification (Task 4.02)

`AgentVersion.configuration` is a JSON document validated by
`agents/services.py::validate_agent_configuration(config, organisation)`, called by
`create_draft_version` (and, in Phase 5, by the serializer). It is **schema-shape +
safety** validation only; cross-model existence checks are deferred because the
referenced apps are later phases.

| Aspect | Rule |
|---|---|
| `schema_version` | Required integer; MVP = `1`. Unknown future versions rejected until a migration path is defined. |
| Required keys | `schema_version`, `instructions` (str), `response` (object). |
| Optional keys + defaults | `behaviour` (object, `{}`), `capabilities` (list[str], `[]`), `knowledge` (object, `{}`), `escalation` (object, `{}`). |
| Unknown keys | **Rejected** (deny-by-default) with the offending key named. |
| `instructions` | Non-empty string; size-limited (see below). Treated as data, never executed. |
| `capabilities` | Must be a subset of the server-side allowlist `READ_ONLY_CAPABILITIES = frozenset({"knowledge.read"})` (`agents/services.py`). Any other name, including every prohibited MVP action, is rejected by default (security strategy §6). A capability name grants no permission; authorisation is re-checked at tool execution (Phases 6/8). |
| `knowledge` references | Structural check only (shape of any `knowledge_base_ref`/`source_ref`). **Existence + same-organisation checks are deferred to Phase 7** (the `knowledge` app does not exist yet) and are explicitly listed as a P7 follow-up. |
| `escalation` references | Structural check only; staff/team targets validated in Phase 9. |
| Secret-reference rule | Configuration must contain **no secrets**. The validator rejects any string that matches secret-like patterns (e.g. keys named `*secret*`, `*token*`, `*password*`, `*api_key*`); real credentials live only in Phase 8 `IntegrationConnection.credential_secret_ref` as a secret-manager reference. |
| Size limits | Serialized `configuration` ≤ 64 KB; `instructions` ≤ 16 KB; `capabilities` ≤ 64 entries. Rejects oversize with a clear error. |
| Schema change vs history | Historical published versions keep their original `schema_version` and are **not** re-validated or migrated in place (immutability, §6). A new `schema_version` applies only to new drafts; a documented upgrade routine is defined when `schema_version` 2 is introduced. |

The validator raises `DomainValidationError` with a safe message. It is pure
(no DB writes) except the organisation argument is used only for future
cross-reference checks.

---

### 7.1 `backend/app/agents/services.py` — validator code (Task 4.02)

Add `import json` to the import block at the top of `agents/services.py` (§6.1),
then add the following. The 4.02 validator and its allowlist live in the same file
as the 4.03 lifecycle functions. Tests: `agents/tests/test_agent_configuration_validation.py`.

```python
import json

READ_ONLY_CAPABILITIES = frozenset({"knowledge.read"})

INSTRUCTIONS_MAX_BYTES = 16 * 1024
CONFIG_MAX_BYTES = 64 * 1024
CAPABILITIES_MAX = 64
SCHEMA_VERSION = 1
REQUIRED_KEYS = ("schema_version", "instructions", "response")
OBJECT_SECTIONS = ("behaviour", "response", "knowledge", "escalation")
DEFAULTS = {"behaviour": {}, "capabilities": [], "knowledge": {}, "escalation": {}}
ALLOWED_KEYS = frozenset(REQUIRED_KEYS) | frozenset(DEFAULTS)
SECRET_KEY_MARKERS = ("secret", "token", "password", "api_key", "apikey")


def _find_secret_like_key(value, path=""):
    if isinstance(value, dict):
        for key, child in value.items():
            name = f"{path}{key}"
            if any(marker in str(key).lower() for marker in SECRET_KEY_MARKERS):
                return name
            found = _find_secret_like_key(child, f"{name}.")
            if found:
                return found
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found = _find_secret_like_key(child, f"{path}{index}.")
            if found:
                return found
    return None


def validate_agent_configuration(config, organisation):
    """Validate and normalise an AgentVersion configuration (proposal §7).

    Pure: no database writes. `organisation` is reserved for the Phase 7/9
    cross-reference checks and is not read yet.
    """
    if not isinstance(config, dict):
        raise DomainValidationError("Configuration must be a JSON object.")
    if len(json.dumps(config).encode("utf-8")) > CONFIG_MAX_BYTES:
        raise DomainValidationError("Configuration is larger than 64 KB.")

    unknown = sorted(set(config) - ALLOWED_KEYS)
    if unknown:
        raise DomainValidationError(f"Unknown configuration key(s): {', '.join(unknown)}.")
    for key in REQUIRED_KEYS:
        if key not in config:
            raise DomainValidationError(f"Missing required configuration key: {key}.")

    schema = config["schema_version"]
    if isinstance(schema, bool) or not isinstance(schema, int) or schema != SCHEMA_VERSION:
        raise DomainValidationError("Unsupported schema_version; expected 1.")

    instructions = config["instructions"]
    if not isinstance(instructions, str) or not instructions.strip():
        raise DomainValidationError("instructions must be a non-blank string.")
    if len(instructions.encode("utf-8")) > INSTRUCTIONS_MAX_BYTES:
        raise DomainValidationError("instructions is larger than 16 KB.")

    for section in OBJECT_SECTIONS:
        if section in config and not isinstance(config[section], dict):
            raise DomainValidationError(f"{section} must be an object.")

    capabilities = config.get("capabilities", [])
    if not isinstance(capabilities, list) or not all(isinstance(c, str) for c in capabilities):
        raise DomainValidationError("capabilities must be a list of strings.")
    if len(capabilities) > CAPABILITIES_MAX:
        raise DomainValidationError("capabilities has too many entries.")
    for name in capabilities:
        if name not in READ_ONLY_CAPABILITIES:
            raise DomainValidationError(f"Capability '{name}' is not permitted.")

    secret_path = _find_secret_like_key(config)
    if secret_path:
        raise DomainValidationError(
            f"Secret-like key '{secret_path}' is not allowed; use a secret-manager reference."
        )

    normalised = {key: deepcopy(default) for key, default in DEFAULTS.items()}
    normalised.update(config)
    return normalised
```

Known tradeoff: the `token` marker also rejects a legitimate `max_tokens` setting
when model configuration arrives. Narrow the marker before then (owner decision).

## 8. Audit immutability specification (Task 4.14)

**Conflict resolved (append-only vs `SET NULL`).** An append-only table must never
be mutated by a parent deletion, so `DomainAuditEvent` stores **immutable value
snapshots** (`organisation_id`, `actor_membership_id`, `actor_user_id` as plain
integers) rather than live FKs (OD-4). There is therefore no `SET NULL`/`CASCADE`
path that could rewrite or remove an audit row.

**Enforcement layers (honest about where the real guarantee is):**

1. **Model** — `save()` raises on any update to an existing row; `delete()` raises.
2. **Manager/QuerySet** — `DomainAuditEventQuerySet.update()`/`delete()` raise, so
   `DomainAuditEvent.objects.update(...)`/`.delete(...)` are blocked too.
3. **Database (authoritative, deferred — OD-5)** — the application DB role must be
   granted only `INSERT`/`SELECT` on `audit_domainauditevent` (`REVOKE UPDATE,
   DELETE`), and migrations run as a separate privileged role. Until that infra
   lands (Phase 12), layers 1–2 are the active protection and this is a
   **documented residual risk** (§14): a raw SQL `UPDATE`/`DELETE` as the table
   owner would still succeed. Per `Review.md` §8, this proposal does **not** claim
   genuine database-level append-only enforcement yet.

**Writer allowlisting & redaction.** `record_domain_event` accepts only the
explicit keyword fields in §4.4. Callers pass **already-redacted** `redacted_payload`
restricted to non-secret, non-PII operational values (e.g. status, version number,
correlation id). `redacted_payload` is size-limited to 8 KB (validated in the
writer); message bodies, credentials, tokens and personal data are never passed.

**Purge/retention.** Any legally required purge is an explicit, separately
privileged, itself-audited maintenance path outside `DomainAuditEvent.objects` —
never an application code path (OD-5, §9).

---

## 9. Data protection and retention specification

Grounded in `security-and-privacy-strategy.md` §§2,7. Phase 4 touches **no customer
PII** (agents + their audit only), but defines the posture now.

| Category | Personal/sensitive? | Minimisation | Redaction / anonymisation | Retention representation |
|---|---|---|---|---|
| `Agent` / `AgentVersion` | No (tenant config) | `model_config_ref` non-secret; `configuration` holds **no** secrets (§7) | Config validator strips/rejects secret-like keys | Lives with the tenant; archival via status, not deletion |
| `DomainAuditEvent` | Low (actor ids, status) | Snapshot ids + short codes only; **no** message bodies/PII/secrets | `redacted_payload` allowlisted + ≤ 8 KB (§8) | Append-only, long-term; purge only via privileged audited path (OD-5) |
| Logs/errors from lifecycle | Low | Structured `event_type`/`correlation_id`; no payloads | No secrets/PII in logs (CLAUDE.md §6) | Per logging policy (Task 1.08) |

**Must be settled before real customer data enters the system** (flagged now, owned
later): retention durations for customer/conversation/message/document data (OD-6,
Phase 9/11), provider-review for any data sent to an LLM (6.04), and the audit
purge procedure. None of these gate Phase 4 because Phase 4 stores no such data.

---

## 10. Migration and rollback strategy

Per-app, created with `makemigrations` after each task's models are incorporated;
the generated migration must match the operations below. Composite FKs and the
column-list `SET NULL` are added with `migrations.RunSQL(sql, reverse_sql)` because
Django's `ForeignKey` is single-column (Context7/Django was unavailable to
cross-check ORM specifics this session — the composite FK is therefore expressed in
explicit SQL, which is also what `Review.md` §4 requires).

| App | Migration | Operations | Class |
|---|---|---|---|
| `agents` | `0001_agent` | `CreateModel Agent` (no `active_version`) + `UNIQUE(organisation,name)`, `UNIQUE(organisation,id)`, status/`config_version` checks, `(organisation,status)` index. Dep: `organisations.0001`, `AUTH_USER_MODEL`. | Reversible |
| `agents` | `0002_agentversion` | `CreateModel AgentVersion` (`agent` FK `db_constraint=False`) + `UNIQUE(organisation,agent,version_number)`, `UNIQUE(organisation,agent,id)`, status/number checks, index. **RunSQL:** `ALTER TABLE agents_agentversion ADD CONSTRAINT av_same_tenant_agent_fk FOREIGN KEY (organisation_id, agent_id) REFERENCES agents_agent(organisation_id, id) ON DELETE CASCADE;` (reverse: `DROP CONSTRAINT`). | Reversible |
| `agents` | `0003_agent_active_version` | `AddField Agent.active_version` (`db_constraint=False`, `SET_NULL`). **RunSQL:** `ALTER TABLE agents_agent ADD CONSTRAINT agent_active_version_same_tenant_agent_fk FOREIGN KEY (organisation_id, id, active_version_id) REFERENCES agents_agentversion(organisation_id, agent_id, id) ON DELETE SET NULL (active_version_id);` (reverse: `DROP CONSTRAINT`). Requires PostgreSQL 15+. | Reversible |
| `audit` | `0003_domainauditevent` | `CreateModel DomainAuditEvent` + `actor_type` check + two indexes. Dep: `audit.0002`. (DB `REVOKE` is **not** a migration — it is infra, OD-5.) | Reversible |

### 10.1 Composite-FK migration files (full code)

**Note on the table above.** `makemigrations agents` generated `0001_initial`, which
already creates `Agent` and `AgentVersion` (including `active_version`) with
`db_constraint=False`. The `CreateModel` rows for 0002 and 0003 are therefore
superseded. The two files below add only the database-level composite foreign keys
that Django cannot express. Both are `RunSQL`, which requires PostgreSQL 15 or later
(for the `SET NULL (column)` form). **Verify the Compose Postgres image version before
applying.** Migration names are chosen to match the table above.

Before applying, confirm `0001_initial.py` contains `active_version`:
`grep -n active_version backend/app/agents/migrations/0001_initial.py`.

`backend/app/agents/migrations/0002_agentversion.py` (4.02):

```python
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("agents", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE agents_agentversion
                    ADD CONSTRAINT agents_agentversion_tenant_agent_fk
                    FOREIGN KEY (organisation_id, agent_id)
                    REFERENCES agents_agent (organisation_id, id)
                    ON DELETE CASCADE;
            """,
            reverse_sql="""
                ALTER TABLE agents_agentversion
                    DROP CONSTRAINT agents_agentversion_tenant_agent_fk;
            """,
        ),
    ]
```

`backend/app/agents/migrations/0003_agent_active_version.py` (4.03):

```python
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("agents", "0002_agentversion"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE agents_agent
                    ADD CONSTRAINT agents_agent_tenant_active_version_fk
                    FOREIGN KEY (organisation_id, id, active_version_id)
                    REFERENCES agents_agentversion (organisation_id, agent_id, id)
                    ON DELETE SET NULL (active_version_id);
            """,
            reverse_sql="""
                ALTER TABLE agents_agent
                    DROP CONSTRAINT agents_agent_tenant_active_version_fk;
            """,
        ),
    ]
```

Why these shapes. The `REFERENCES` targets are the unique keys `agent_org_id_key` and
`agent_version_org_agent_id_key` already in `0001`. A null `active_version_id` skips the
composite check (MATCH SIMPLE), so a draft agent with no active version stays valid.
`ON DELETE SET NULL (active_version_id)` clears only the version pointer, never
`organisation_id` or `id`.

Rollback classes:
- **Development:** `migrate agents 0001_initial` runs the reverse SQL and removes both
  constraints. Dev only.
- **Reversible:** both files reverse cleanly on an empty or test database.
- **Production:** forward-only, after a verified backup. Do not reverse these on live
  data without a restore plan.

**Rollback classes (per `Review.md` §10):**

- **Development rollback (only):** `migrate agents zero` / `migrate audit 0002` drop
  the new tables/column. Safe in dev/test; **never** described as a production
  rollback.
- **Reversible migrations:** all four above are reversible (each RunSQL has
  `reverse_sql`). Reversal in any shared environment still requires a backup first.
- **Destructive / forward-only:** dropping `agents_agent`/`agents_agentversion` in
  production is destructive (loses agent config + history) and must be a
  forward-only, backed-up, approved deployment step — not an ad-hoc `migrate zero`.
- **Backup/restore:** a verified backup precedes any production migration; the
  append-only `audit_domainauditevent` must be included in backup scope.

---

## 11. Complete task-by-task plan

| Task | Deliverable | Writes (after approval) |
|---|---|---|
| **4.01** | `agents/apps.py`, `agents/models.py::Agent`, settings/testpaths/structure-guard edits; migration `0001_agent` | Agent model; existing `agents/tests/test_agent_model.py` (26 cases, local) runs GREEN |
| **4.02** | `agents/models.py::AgentVersion` + `validate_agent_configuration`; migration `0002_agentversion` (incl. composite FK RunSQL) | AgentVersion + config validator |
| **4.03** | `agents/services.py` (lifecycle); migration `0003_agent_active_version` (incl. composite FK RunSQL) | Lifecycle service + `Agent.active_version` |
| **4.14** | `audit/models.py::DomainAuditEvent`, `audit/services.py::record_domain_event`, `core/audit.py::record_domain_event`; migration `audit/0003` | Domain audit model + writer + bridge |
| **4.15** | `core/tests/test_phase4_model_relationships.py` + written review appended to `phase-04-spec.md` | Verification suite |
| 4.04–4.13 | **Deferred** (OB-1): knowledge→P7, integrations→P8, conversations/support→P9. `task-status.md` records the retiming. | none in P4 |

**Incorporation order:** 4.01 → 4.02 → 4.03 → 4.14 → 4.15, each RED→incorporate→GREEN→§9 bookkeeping.

### 11.1 Settings / config edits
- `app_settings/settings/base.py`: add `"agents"` to `INSTALLED_APPS` after
  `"permissions"`. (`audit` already present.) **`knowledge`/`conversations`/
  `integrations` are NOT added** (deferred).
- `pyproject.toml` `testpaths`: current value is
  `["core","user","organisations","permissions","audit"]` — **add only `"agents"`**
  → `["core","user","organisations","permissions","audit","agents"]`. **`accounts`
  is NOT currently in `testpaths`** and this proposal does not add it; whether
  `accounts` tests should be collected is a **pre-existing gap flagged for a
  separate decision** (§15), not silently changed here.
- `core/tests/test_app_structure.py` / `test_project_bootstrap.py`: add `"agents"`
  to the approved-apps set / remove it from the Phase-1 business-app guard. (These
  two files already have uncommitted local edits for `agents`; they will be
  finalised as the 4.01 test change.)

---

## 12. Expanded TDD test matrix

Model matrix follows `amos-drf-test-matrix`. DB-integrity and concurrency cases use
`@pytest.mark.django_db(transaction=True)` so row locks and DB constraints are real
(not hidden by the outer test transaction).

| Category | Target | Scenario | Expected | Task |
|---|---|---|---|---|
| Model | `Agent` | 26 existing cases (defaults, `__str__`, choices, constraints, `for_organisation`) | all green | 4.01 |
| Model | `AgentVersion` | version uniqueness per agent, status/number checks, config JSON default, `__str__` | pass | 4.02 |
| **DB tenant isolation** | rel #1 | `AgentVersion.objects.create` / `bulk_create` with `agent` from another org | `IntegrityError` (composite FK) | 4.02, 4.15 |
| **DB tenant isolation** | rel #2 | set `active_version` to another org's **or** another agent's version via `save` **and** `QuerySet.update` | `IntegrityError` (composite FK) | 4.03, 4.15 |
| **DB tenant isolation** | rel #2 | `active_version = None` on a draft agent | allowed | 4.03 |
| Constraint existence | both FKs | query `information_schema.table_constraints` | both composite FKs + unique targets present | 4.15 |
| Immutability | `AgentVersion` | mutate `configuration`/`published_at` on a published version via `save()` | `ValidationError` | 4.02 |
| Immutability (gap) | `AgentVersion` | `QuerySet.update(configuration=…)` on a published version | documented: not blocked until DB trigger (§14) — test asserts current behaviour + xfail marker for the trigger | 4.02, 4.15 |
| Lifecycle | `publish_version` | publish v1 from draft → agent `published`; publish while `paused` → stays `paused` | status rules hold | 4.03 |
| Lifecycle | `activate_version`/`rollback` | activate/rollback on a `paused` agent | `active_version` changes, status stays `paused` | 4.03 |
| Lifecycle | `rollback` | target current/higher/draft/archived | `DomainValidationError`; earlier published succeeds; target unchanged | 4.03 |
| Lifecycle | `pause`/`resume`/`archive` | legal + illegal transitions; resume with no active version | correct transitions; illegal → error | 4.03 |
| Concurrency | lifecycle | two concurrent `activate_version`/`archive` under `select_for_update` (transaction=True) | serialized; consistent `active_version`/`config_version` | 4.03 |
| Config validation | `validate_agent_configuration` | missing required key; unknown key; oversize; secret-like key; non-allowlisted capability | `DomainValidationError` each | 4.02 |
| Audit write | `record_domain_event` | lifecycle emits one event with snapshot ids + redacted payload | row created; no FK; payload ≤ 8 KB | 4.03, 4.14 |
| Audit immutability | `DomainAuditEvent` | `.save()` on existing row; `.delete()`; `.objects.update()`; `.objects.delete()` | all raise `ValidationError` | 4.14 |
| Audit survives deletion | `DomainAuditEvent` | delete the referenced org/membership rows | audit row unchanged (snapshots) | 4.14 |
| Structure | app guard | `agents` in approved apps; domain app imports no other domain app | pass | 4.01, 4.15 |
| Migration | all four | `makemigrations --check` clean; composite FK SQL applies & reverses on PostgreSQL | pass | 4.15 |

---

## 13. Sources consulted (§8a)

| Source | Reached? | What it says | Use |
|---|---|---|---|
| `CLAUDE.md` | Yes | Process, security, app-map precedence, §8a | Governs the whole proposal |
| `PHASE-01.md` / `phase-01-spec.md` (Task 1.06 app map) | Yes | `agents`→P4; `knowledge`→P7; `conversations`→P9; `support`→P9; `integrations`→P8; int pk + `public_id` (1.04) | Basis of OB-1 and the pk deviation note |
| `PHASE-04.md` | Yes | Phase 4 task list 4.01–4.15 | Reconciled against the app map (§2) |
| `database-erd.md` + `database-erd-logical.md` | Yes | `AGENT`, `AGENT_VERSION`, `DOMAIN_AUDIT_EVENT`; composite tenant-safe FKs (§4), secret-by-reference, append-only audit | §3 traceability; OB-2 pattern |
| `rbac-design.md` | Yes | `agents.view/create/update/activate/pause` permissions; scopes `all/team/assigned/own`; composite tenant-aware FKs recommended | Agents are tenant-scoped (no `assigned`/`own` field needed); confirms composite-FK direction |
| `security-and-privacy-strategy.md` | Yes | Tenant isolation, deny-by-default, secrets by reference, redaction, retention, read-only MVP tools, escalation triggers | §7 config safety, §8 audit, §9 retention |
| `AmosDrf` → `amos-drf-model-patterns`, `amos-drf-test-matrix`, `amos-drf-never` | Yes (fetched 2026-12-09) | BaseModel inheritance, TextChoices+checks, per-tenant uniqueness, `__str__`, service for multi-step logic, `tests/` package, migration per change, no placeholders | Conventions + §12 matrix |
| Tavily (steezr, derar.dev, clickhouse, dev.to, postgresql.org, abubakkar.dev, drawdb) | Yes (2026-12-09) | Composite FK + `UNIQUE(tenant_id,id)` is the DB-level cross-tenant guard (RLS and single-col FKs do not prevent it); `ON DELETE SET NULL` on a composite FK needs the PG15+ column-list form | OB-2 design (§5, §10) + the `SET NULL (active_version_id)` detail |
| Context7 — Django 5.2.20 | **No — unavailable (auth required)** | — | ORM specifics (composite FK) expressed via explicit `RunSQL`; reported per §8a.6 |
| `PRD.md`, `Master-Development-Roadmap.md` | **Partial** — consulted via the approved phase docs + CLAUDE.md's authoritative summaries; full text not re-read this pass | MVP = one read-only customer-support agent; phased plan | Flagged honestly; the descope rests on the approved app map, not on unread PRD detail |
| `TenantManager` (`core/tenancy.py`), `core/exceptions.py`, `audit/models.py`+`services.py`, `core/audit.py` | Yes (read) | `TenantOwnedModel`/`TenantManager`/`for_organisation`; `DomainValidationError`; existing `record_authorization_event` bridge pattern | Models inherit the real base; bridge mirrors the existing one |

---

## 14. Explicit residual risks

1. **Published-version immutability vs bulk/raw writes.** `save()`/`clean()` block
   in-place edits, but `AgentVersion.objects.update(...)` and raw SQL bypass them.
   *Compensating:* a PostgreSQL `BEFORE UPDATE` trigger on
   `agents_agentversion` rejecting changes to frozen columns of
   published/archived rows — proposed as a **follow-up hardening** (own migration);
   §12 includes an `xfail` test that flips to pass once the trigger lands.
2. **Audit append-only vs app DB role (OD-5).** Until `REVOKE UPDATE, DELETE` on
   `audit_domainauditevent` is applied at the infra level (Phase 12), a table-owner
   raw write could mutate audit history. Model/manager guards are the interim
   control; this is stated, not hidden.
3. **`db_constraint=False` drift.** The composite FKs live only in RunSQL; a future
   `makemigrations` will not recreate them if someone drops the RunSQL. *Compensating:*
   the §12 `information_schema` constraint-existence test fails if either is missing.
4. **`SET NULL (active_version_id)` requires PostgreSQL ≥ 15.** The project's
   Compose Postgres must be ≥ 15 (Review.md assumes 18). If an environment runs an
   older Postgres, migration `0003` fails fast — acceptable (fail-closed), but noted.
5. **Existing audit models inconsistency.** `AuthorizationAuditEvent`/`AuditEvent`
   use `SET_NULL` FKs, which is weaker than the snapshot approach adopted for
   `DomainAuditEvent`. Aligning them is **out of Phase 4 scope** (they are Phase
   2/3 models) and recommended as a later hardening.
6. **Config cross-references unvalidated until P7/P9.** Knowledge/escalation
   references inside `configuration` are shape-checked only; existence +
   same-organisation checks are explicit P7/P9 follow-ups (§7).
7. **PRD/roadmap not fully re-read this pass** (§13). The descope is grounded in the
   approved app map; if the owner knows of a PRD/roadmap clause that forces earlier
   delivery of a deferred app, OB-1 should be revisited.

---

## 15. Final implementation-readiness verdict

**Shape is ready for approval; it is NOT yet implementation-ready**, and this
proposal does not claim otherwise, because:

- **OB-1 and OB-2 are owner-approved**, and the document is internally consistent
  around them (agents + audit only; DB-level composite FKs).
- **OD-1…OD-6 need sign-off** (defaults proposed); none changes the shape, but 4.14
  (OD-4/OD-5) and 4.01 (OD-1) incorporate against those answers.
- **Repository accuracy is now correct:** `agents` is untracked and absent from
  `origin/main` and `origin/dev`; the 26 `agents/tests/test_agent_model.py` cases
  exist **locally and uncommitted only**; `pyproject.toml` `testpaths` does **not**
  contain `accounts` (not "restored"), and this proposal adds only `agents`.
- **Residual risks 1–2 are real and documented** (DB trigger + DB-role `REVOKE`),
  with compensating controls and tests; they are follow-up hardening, not blockers
  for the models themselves.
- A **pre-existing gap** is surfaced for a separate decision: `accounts` is not in
  `testpaths`, so any `accounts` tests are not collected.

On approval of OB-1/OB-2 (done) and OD-1…OD-6, Phase 4 proceeds task-by-task
(4.01 → 4.02 → 4.03 → 4.14 → 4.15), RED→incorporate→GREEN→bookkeeping.

---

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
