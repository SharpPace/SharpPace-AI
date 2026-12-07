# SharpPace — Complete Tenant-Aware ERD & RBAC Data Model

**Jira:** SHARP-19 — Design tenant-aware PostgreSQL schema and ER diagrams  
**Status:** Logical design proposal — review before migrations  
**Scope:** MVP customer-support agent, designed to extend to other SME workflows  
**Primary database:** PostgreSQL; pgvector for knowledge embeddings where selected

## 1. Design decisions

1. A global `User` is not a tenant identity. All tenant actions require an active `TenantMembership` in the selected tenant.
2. Tenant ownership is a protected legal/administrative relationship represented separately from ordinary RBAC roles. Owner authority must not depend solely on a role row that an administrator could edit.
3. RBAC uses a platform-managed permission catalogue and tenant-owned roles, groups, assignments and grants. Customers select approved permissions; they cannot create executable permission keys.
4. Authorization groups and operational teams are separate concepts. Groups bundle roles; teams represent operational assignment boundaries for resources such as conversations.
5. Direct membership-role assignments and group-inherited role assignments are supported. Nested groups, arbitrary deny policies and a general-purpose policy language are out of MVP scope.
6. Every tenant-owned record and every tenant-owned relationship is tenant-scoped. Composite foreign keys prevent records from different tenants being linked accidentally.
7. React receives effective capabilities as a UI projection. Django/DRF remains the authority for every API, object, queryset and service operation.
8. FastAPI receives a signed, short-lived internal context from Django. It does not trust browser-supplied roles, tenant IDs or permissions.
9. Credentials are stored in a secret manager; database rows contain references only.
10. This is a logical model. Django app migrations are created later by the apps that own each model.

## 2. ERD coverage

The saved Mermaid diagram **SharpPace — Complete Tenant-Aware Product ERD & RBAC** covers these areas:

- Identity and tenant lifecycle: `USER`, `TENANT`, `TENANT_MEMBERSHIP`, `TENANT_OWNERSHIP`, `TENANT_INVITATION`.
- Authorization administration: `TENANT_GROUP`, `GROUP_MEMBERSHIP`, `TENANT_ROLE`, `PERMISSION_DEFINITION`, `ROLE_PERMISSION_GRANT`, `MEMBERSHIP_ROLE`, `GROUP_ROLE`, `AUTHORIZATION_AUDIT_EVENT`.
- Operational teams and resource scope: `TENANT_TEAM`, `TEAM_MEMBERSHIP`.
- UI capability metadata: `NAVIGATION_DEFINITION`, `DASHBOARD_WIDGET_DEFINITION`, `TENANT_DASHBOARD`, `TENANT_DASHBOARD_WIDGET`.
- Customer and integration boundary: `CUSTOMER`, `CHANNEL_CONNECTION`, `INTEGRATION_CONNECTION`.
- Agent runtime/configuration: `AGENT`, `AGENT_VERSION`, `TOOL_DEFINITION`, `AGENT_TOOL`, `AGENT_RUN`, `TOOL_EXECUTION`, `ACTION_APPROVAL`.
- Knowledge: `KNOWLEDGE_SOURCE`, `KNOWLEDGE_INGESTION_JOB`, `KNOWLEDGE_DOCUMENT`, `KNOWLEDGE_CHUNK`.
- Customer support: `CONVERSATION`, `MESSAGE`, `HUMAN_ESCALATION`.
- Business audit: `DOMAIN_AUDIT_EVENT`.

Diagram link: https://mermaid.ai/app/projects/58108af4-9973-4aae-ad36-027b5136545d/diagrams/fec30a80-f2b3-490f-8a4a-12804678d246/version/v0.1/edit?utm_source=mermaid_app_widget&utm_medium=mermaid-chatgpt-app

## 3. RBAC model — authoritative rules

### 3.1 Permission catalogue

`PERMISSION_DEFINITION` is platform-managed and seeded/versioned by code migrations. Suggested attributes beyond the ERD's visible columns include `description`, `is_sensitive`, `introduced_in_version`, `deprecated_at`, and optional API/action metadata.

Use stable keys in the form `<resource>.<action>`, for example:

- `dashboard.view`
- `members.view`, `members.invite`, `members.update`, `members.suspend`, `members.remove`
- `groups.view`, `groups.create`, `groups.update`, `groups.archive`
- `roles.view`, `roles.create`, `roles.update`, `roles.archive`, `roles.assign`
- `permissions.view`, `permissions.assign`
- `agents.view`, `agents.create`, `agents.configure`, `agents.publish`, `agents.pause`
- `knowledge.view`, `knowledge.source.create`, `knowledge.ingest`, `knowledge.update`, `knowledge.archive`
- `conversations.view`, `conversations.reply`, `conversations.assign`, `conversations.close`, `conversations.export`
- `escalations.view`, `escalations.assign`, `escalations.resolve`
- `integrations.view`, `integrations.connect`, `integrations.update`, `integrations.disconnect`
- `analytics.view`, `analytics.export`, `audit.view`
- `billing.view`, `billing.manage`

Avoid one permission per React component. Permissions represent meaningful protected capabilities and API/domain operations. Destructive, financial, export, integration-secret and permission-administration actions must be separately permissioned.

### 3.2 Roles, groups and assignments

- A `TenantRole` belongs to exactly one tenant. System role templates are copied/instantiated into a tenant; they are not global role assignments.
- A `TenantGroup` belongs to one tenant and contains memberships through `GroupMembership`.
- `MembershipRole` grants a role directly to one tenant membership.
- `GroupRole` grants a role to all eligible memberships of a tenant group.
- `RolePermissionGrant` connects a tenant role to one platform permission and an allowed data scope.
- No nested groups or role inheritance in MVP.
- A revoked/suspended membership must not contribute direct or inherited grants, even if assignment rows remain for audit/history.

### 3.3 Scope semantics

Use a controlled enum, not free-form text. Recommended MVP values:

| Scope | Meaning |
|---|---|
| `tenant` | All records of the resource inside the active tenant |
| `assigned` | Records assigned to the current membership |
| `own` | Records created/owned by the current membership, where meaningful |
| `team` | Records assigned to a team the membership belongs to |

`team` uses `TenantTeam`/`TeamMembership`; do not treat an authorization group as an operational team. Only expose `team` for resources with explicit team ownership fields.

A permission grant is a tuple of permission + scope. If a membership receives the same permission through multiple roles, the effective result is the union of the explicitly granted record sets, not an accidental conversion to tenant-wide access. The queryset scope resolver must preserve that union precisely. If combining scopes becomes ambiguous for a permission, reject the conflicting role configuration or define a resource-specific combination rule; never silently widen access.

### 3.4 Owner is not an ordinary role

`TenantOwnership` is a separate protected relationship. Owner-only capabilities are derived from active ownership and are not assignable by ordinary role editing. An owner may also hold ordinary roles, but removing a role must not remove ownership.

Required invariants:

- A tenant must always have at least one active owner while it is operational.
- Multiple active owners may be supported; do not hard-code a single owner if shared ownership is needed.
- The last active owner cannot be removed, suspended, demoted or have ownership ended through ordinary member/role APIs.
- Ownership transfer is a dedicated transaction: current owner re-authenticates, successor accepts, transfer is audited, and the tenant's active-owner invariant is checked under a row lock.
- Platform emergency intervention is a separate, highly restricted and audited process; it is not an ordinary tenant permission.
- Tenant deletion/closure is a separate lifecycle process, not a side effect of deleting the owner.

Enforce the last-owner rule in a transactional domain service using `SELECT ... FOR UPDATE` on the tenant/ownership rows. A simple row-level `CHECK` constraint cannot enforce a cross-row last-owner invariant. Add a partial unique index only if product policy limits the number of active owners to one; otherwise do not add it.

## 4. Tenant isolation and relational constraints

Every tenant-owned table should have:

- `tenant_id NOT NULL`;
- a unique key `(tenant_id, id)` to support composite references;
- foreign keys to tenant-owned parents using `(tenant_id, parent_id)` → `(tenant_id, id)`;
- indexes beginning with `tenant_id` for common tenant-scoped access paths.

Examples:

- `TenantMembership(tenant_id, user_id)` references `Tenant`; `user_id` references global `User`.
- `GroupMembership(tenant_id, group_id)` references `TenantGroup(tenant_id, id)` and `(tenant_id, membership_id)` references `TenantMembership(tenant_id, id)`.
- `MembershipRole`, `GroupRole`, `RolePermissionGrant`, `TeamMembership`, `Conversation`, `Message`, `AgentRun`, `ToolExecution`, `KnowledgeDocument` and `KnowledgeChunk` use the same composite tenant-safe pattern.
- `Conversation` must not point to an agent, customer, channel connection, assigned membership or assigned team from another tenant.
- `Message` must not point to a conversation or sender membership from another tenant.
- `AgentRun` must reference an agent, agent version and conversation belonging to the same tenant.
- `ToolExecution` must reference an agent run and a valid platform tool definition; `ActionApproval` must reference an execution/conversation within the same tenant.

Add explicit uniqueness constraints:

- `TenantMembership`: unique `(tenant_id, user_id)` for one durable membership row; retain history by status changes rather than creating duplicate membership rows. If multiple historical rows are required, use a partial unique index for one active membership and document the lifecycle.
- `TenantOwnership`: unique active ownership row per `(tenant_id, membership_id)`; allow multiple active owners unless product policy says otherwise.
- `TenantInvitation`: unique pending invitation per `(tenant_id, normalized_email)`; token hash unique; token single-use and expiring.
- `TenantGroup`: unique `(tenant_id, normalized_name)` for non-archived groups.
- `TenantRole`: unique `(tenant_id, role_key)`; prevent edits to protected owner semantics.
- `GroupMembership`: unique `(tenant_id, group_id, membership_id)`.
- `TeamMembership`: unique `(tenant_id, team_id, membership_id)`.
- `MembershipRole`: unique `(tenant_id, membership_id, role_id)` while active.
- `GroupRole`: unique `(tenant_id, group_id, role_id)` while active.
- `RolePermissionGrant`: unique `(tenant_id, role_id, permission_id, data_scope)` if multiple scopes per permission are allowed; otherwise unique `(tenant_id, role_id, permission_id)` and store one explicit scope policy.
- `AgentVersion`: unique `(tenant_id, agent_id, version_number)`.
- `AgentTool`: unique `(tenant_id, agent_version_id, tool_definition_id)`.
- `KnowledgeChunk`: unique `(tenant_id, document_id, chunk_index)`.
- `TenantDashboardWidget`: unique `(tenant_id, dashboard_id, widget_definition_id)`.

Use database check constraints for valid state values, non-negative counters, valid version numbers and mutually exclusive fields where possible. Use `ON DELETE RESTRICT` for ownership, membership and audit references; prefer archival/status transitions for operational records. Define cascade behaviour explicitly for disposable derived data only.

## 5. Identity, membership and invitation lifecycle

Suggested membership states: `invited` (if represented before acceptance), `active`, `suspended`, `revoked`, `expired`. A pending invitation is normally stored in `TenantInvitation`, not as an active membership.

Invitation acceptance must validate the single-use hashed token, expiry, normalized email/account identity and tenant state. Accepting creates or activates the tenant membership and then assigns only the explicitly selected initial role/group.

Removing a member revokes the tenant membership; it does not delete the global user or their other tenant memberships. Revocation must:

1. Mark the membership revoked in a transaction and increment `authorization_version`.
2. Prevent new API requests immediately through active-membership validation.
3. Invalidate tenant sessions/refresh tokens and permission/capability caches.
4. Make group and direct role assignments ineffective; preserve assignment history where audit requires it.
5. Reassign or queue the member's conversations, escalations and outstanding work.
6. Revalidate/cancel queued jobs and internal AI operations carrying the old actor context.
7. Revoke tenant-scoped credentials or invitations created by the member where policy requires.
8. Write an immutable authorization/domain audit event.
9. Preserve historical conversations, messages and audit records according to retention policy; do not automatically erase a global account or unrelated tenant data.

## 6. Authorization service and frontend contract

Django owns one central tenant-aware authorization service. It exposes operations equivalent to:

- `get_effective_permissions(membership, tenant)`;
- `has_tenant_permission(membership, tenant, permission, obj=None)`;
- `filter_queryset_by_scope(membership, tenant, permission, queryset)`;
- `get_capability_document(membership, tenant)`.

DRF request permission classes call the service for action-level checks. Queryset helpers enforce list visibility. Object checks protect retrieve/update/delete and domain operations. Creation validates the requested tenant and related-object ownership before saving. Critical domain services re-check sensitive operations so internal callers cannot bypass API permissions.

The frontend endpoint should be tenant-scoped, e.g. `GET /api/v1/tenants/{tenant_id}/me/capabilities/`. The server derives the user from authentication, verifies active membership, and returns effective capability keys plus permitted navigation/widget metadata. The response is a UI projection, not an authorization token. React may hide routes/buttons but every backend request re-authorizes. Do not send all tenant roles/grants to the browser unless a role-management screen explicitly needs a safe, filtered catalogue.

FastAPI must validate an authenticated short-lived internal request context (issuer, audience, signature, expiry, tenant, actor/membership, correlation ID, and narrowly scoped operation context). Browser clients must never call privileged FastAPI operations directly using self-asserted permission claims.

## 7. Audit, approvals and secret handling

`AuthorizationAuditEvent` records membership, group, role, grant, invitation, owner and permission-administration changes. Include actor type for system/platform actions, target identity, event type, timestamp, correlation/request ID and redacted before/after changes. Audit events should be append-only to application roles.

`DomainAuditEvent` records material business actions separately from authorization administration. Avoid duplicating every low-level read event; define event classes and retention based on risk and legal/product needs.

`ActionApproval` is a generic record for an explicitly approved high-impact operation. MVP policy should still prohibit autonomous refunds, cancellations, payments, account changes and binding commitments. Approval is not a substitute for the relevant permission, tenant scope, identity verification or business-policy checks.

`IntegrationConnection` and `ChannelConnection` store a secret-manager reference, never raw credentials. Ensure redaction of message payloads, tool inputs/outputs, auth tokens and customer personal data in logs/audit payloads.

## 8. Knowledge and vector model

`KnowledgeSource` represents a configured source; `KnowledgeIngestionJob` tracks a manual or future scheduled refresh; `KnowledgeDocument` stores canonical source identity, content hash, title and processing status; `KnowledgeChunk` stores chunk text and embedding metadata.

For pgvector, do not mix incompatible embedding models/dimensions in one vector column/index. Choose a fixed MVP embedding model and dimension, record model/version metadata, and benchmark index/filter behaviour using tenant-scoped retrieval. If multiple dimensions/models become necessary, use separate tables/partitions or a compatible vector strategy. Keep tenant filtering in every retrieval query; test that similarity search cannot return another tenant's chunks.

## 9. Indexing and PostgreSQL RLS

Initial index candidates (confirm with query plans):

- `TenantMembership(tenant_id, status, user_id)` and unique `(tenant_id, user_id)`.
- `MembershipRole(tenant_id, membership_id)`; `GroupMembership(tenant_id, membership_id)`; `GroupRole(tenant_id, group_id)`; `RolePermissionGrant(tenant_id, role_id, permission_id)`.
- `Conversation(tenant_id, status, started_at)`; `(tenant_id, assigned_membership_id, status)`; `(tenant_id, assigned_team_id, status)`.
- `Message(tenant_id, conversation_id, created_at)`.
- `AgentRun(tenant_id, conversation_id, started_at)`; `ToolExecution(tenant_id, agent_run_id, executed_at)`.
- `KnowledgeDocument(tenant_id, source_id, processing_status)`; `KnowledgeChunk(tenant_id, document_id, chunk_index)` plus the chosen vector index.
- Audit tables `(tenant_id, created_at)` and `(tenant_id, target_type, target_id, created_at)`.

PostgreSQL RLS is defence in depth, not a replacement for service/DRF authorization. Set tenant context transaction-locally only after server-side membership validation. The runtime DB role must not own protected tables or have `BYPASSRLS`; migrations use a separate privileged role. Test connection-pool context reset, async tasks, worker jobs, management commands and system actors. Ensure missing tenant context fails closed.

## 10. Django app ownership (migration boundary)

Proposed model ownership, subject to the architecture design:

- `accounts`: global `User` and authentication identity.
- `tenants`: `Tenant`, `TenantMembership`, `TenantOwnership`, `TenantInvitation`.
- `authorization`: groups, roles, permission catalogue, grants, capability metadata and authorization audit.
- `teams`: operational teams and team memberships.
- `agents`: agents, versions, tool definitions/assignments.
- `knowledge`: sources, ingestion jobs, documents and chunks.
- `inbox` or `conversations`: customers, channel connections, conversations, messages and escalations.
- `integrations`: external integration connections and secret references.
- `runtime`/`agent_runs`: runs, tool executions and approvals (ownership to be finalized in architecture design).
- `audit`: domain audit events if kept separate from authorization audit.

These are logical boundaries, not a commitment to create every app immediately. Each Django app owns its migrations; avoid a central hand-maintained SQL schema that competes with Django migrations.

## 11. Acceptance checklist before architecture design is considered unblocked

- [ ] All tenant-owned entities carry `tenant_id` and have an explicit tenant isolation rule.
- [ ] Every cross-tenant-capable FK is composite tenant-scoped or otherwise constrained to the same tenant.
- [ ] Permission catalogue, roles, groups, direct/group assignment and data-scope semantics are unambiguous.
- [ ] Owner authority is separate from editable role grants; ownership transfer and last-owner protection are transactional.
- [ ] Invitation, membership suspension/revocation and offboarding lifecycles are defined.
- [ ] Permission combination never widens access accidentally; default is deny.
- [ ] Queryset, object, create and service-layer authorization are all covered.
- [ ] Frontend capabilities are a UI projection; API enforcement remains server-side.
- [ ] FastAPI and background jobs receive validated, short-lived tenant/actor context.
- [ ] Navigation/widgets cannot grant permissions.
- [ ] Secrets are referenced, not stored in plaintext; audit payloads are redacted.
- [ ] Retention/deletion rules cover messages, customer data, embeddings, audit and tenant closure.
- [ ] pgvector model/dimension and tenant-filtering strategy is selected and tested.
- [ ] Indexes, uniqueness, state constraints and deletion behaviour are documented.
- [ ] Migration ownership is assigned to Django apps.

**Exit condition:** accept this logical ERD and data-model document as the baseline, then move to the architecture designs. Physical column types, exact app boundaries, API/service sequence diagrams, RLS SQL and migration ordering are refined in the architecture phase before implementation.
