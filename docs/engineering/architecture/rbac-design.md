# SharpPace — Tenant-Scoped Authorization and Permission Architecture

**Status:** Architecture proposal for SHARP-19 review  
**Version:** 1.1  
**Decision:** Django-inspired permission checks with tenant-scoped RBAC and resource-level scope rules.

## 1. Decision

SharpPace will use a **central permission catalogue plus tenant-specific role assignments**.

Every tenant has its own authorization configuration: tenant-owned groups, tenant-owned roles, role-to-permission grants, group-to-role assignments, direct membership-to-role assignments where needed, and optional resource scopes (`all`, `team`, `assigned`, `own`). Permission definitions are platform-managed and versioned. Tenants configure who receives each permission; they do not invent arbitrary permission strings the application does not understand.

This preserves a Django-like `has_perm` mental model while ensuring every permission is evaluated in an explicit tenant context.

## 2. Why not use Django's built-in Group as the tenant group?

Django's built-in `Permission` and `Group` framework is useful for platform-level administration and Django admin integration. However, built-in model permissions are global by model, and Django's default `ModelBackend` does not implement object-level permissions. A group named `Support` is not automatically a separate group for Tenant A and Tenant B.

Therefore:
- Keep Django authentication and `PermissionsMixin` where appropriate.
- Use Django built-in permissions for platform/staff capabilities and admin integration.
- Use tenant-aware `TenantGroup`, `TenantRole`, `PermissionDefinition`, and assignment models for customer organizations.
- Do not use global `auth.Group` or global `user_permissions` as the source of truth for customer tenant grants.

## 3. Permission identity and naming

Use stable, namespaced permission keys. Examples:

```text
dashboard.view
members.view
members.invite
members.update
members.suspend
members.remove
groups.view
groups.create
groups.update
groups.delete
roles.view
roles.create
roles.update
roles.delete
roles.assign
permissions.view
permissions.assign
agents.view
agents.create
agents.update
agents.activate
agents.pause
knowledge.view
knowledge.create_source
knowledge.ingest
knowledge.update
knowledge.delete
conversations.view
conversations.reply
conversations.assign
conversations.close
conversations.export
escalations.view
escalations.assign
escalations.resolve
integrations.view
integrations.connect
integrations.update
integrations.disconnect
analytics.view
audit.view
billing.view
billing.manage
```

Use resource/action pairs in the catalogue, with optional UI surface and API operation mappings. Prefer explicit actions over generic `manage`. Destructive, financial, export, credential and permission-administration actions need distinct permission keys.

Django-style equivalents can be used for model-oriented operations, e.g. `conversations.view_conversation`, `conversations.add_conversation`, `conversations.change_conversation`, `conversations.delete_conversation`, plus domain actions such as `conversations.assign_conversation` and `conversations.export_conversation`.

Do not create a permission for every React component. Create permissions for meaningful capabilities and protected operations. A page can require one or more view permissions; buttons/actions require their own action permissions.

## 4. Authorization model

A user's access is evaluated in an explicit tenant context through their active membership in that tenant.

Effective grants are assembled from:
1. roles assigned directly to the tenant membership;
2. roles assigned to groups containing that membership;
3. permission grants attached to those roles;
4. scope constraints attached to each grant.

For MVP use **allow-only grants** (no general deny rules). A permission must be granted, and each query/action must satisfy at least one applicable grant's scope. Define scope-combination behaviour explicitly; do not accidentally widen access when a user has multiple roles.

A user's role in one tenant must never grant access in another tenant.

### Tenant scope and resource scope are separate

- Tenant scope: does this record belong to the active organization?
- Resource scope: within that organization, which records may this user access?

Initial scope values:
- `all`: all records of that resource in the active tenant;
- `team`: records assigned to the user's team/group, with explicit team ownership semantics;
- `assigned`: records assigned to that user;
- `own`: records created/owned by that user.

Do not treat `team` as `all`. Never accept a tenant ID or scope supplied by the browser as proof of access.

## 5. Django-style API

Expose an explicit tenant-aware check rather than overloading Django's global `has_perm` semantics:

```python
request.user.has_tenant_perm(
    tenant=request.tenant,
    perm="conversations.view",
)

request.user.has_tenant_perm(
    tenant=request.tenant,
    perm="conversations.reply",
    obj=conversation,
)
```

`has_tenant_perm` is a proposed application-level facade, not a built-in Django method. It delegates to one authorization service and is available to DRF permission classes, service-layer code, admin adapters and background jobs.

For list endpoints, authorization must filter the queryset as well as checking the permission:

```python
if not request.user.has_tenant_perm(request.tenant, "conversations.view"):
    raise PermissionDenied

queryset = Conversation.objects.filter(tenant_id=request.tenant.id)
queryset = apply_permission_scope(
    user=request.user,
    tenant=request.tenant,
    permission="conversations.view",
    queryset=queryset,
)
```

For mutations, check action permission, tenant ownership and object scope before changing data:

```python
if not request.user.has_tenant_perm(
    request.tenant, "conversations.assign", obj=conversation
):
    raise PermissionDenied
```

Keep `user.has_perm("app_label.codename")` for platform-wide permissions and Django admin semantics. Do not use thread-local current-tenant state to make global `has_perm` appear tenant-aware; that is implicit and unsafe in async/background execution.

## 6. Enforcement layers

| Layer | Required behaviour |
|---|---|
| React navigation | Hide unavailable links from server-provided capabilities; UX only |
| React routes | Redirect/deny unavailable screens; UX only |
| DRF endpoint | Check permission before returning or mutating data |
| Queryset | Apply tenant filter and resource scope before serialization |
| Service layer | Re-check permission for sensitive domain operations |
| FastAPI internal API | Accept only authenticated, short-lived, validated context from DRF; enforce tool capabilities |
| Background jobs | Carry tenant and actor/service identity explicitly; revalidate before work |
| PostgreSQL | Composite tenant-aware foreign keys; consider RLS as defence in depth |

Never rely on hidden buttons, route guards, frontend-supplied roles, or an unsigned tenant header as authorization.

## 7. Navigation and dashboards

The backend returns a capability document for the active tenant membership, for example:

```json
{
  "tenant_id": "…",
  "membership_id": "…",
  "permissions": ["dashboard.view", "conversations.view", "conversations.reply", "escalations.view"],
  "navigation": [
    {"key": "inbox", "label": "Inbox", "route": "/inbox"},
    {"key": "escalations", "label": "Escalations", "route": "/escalations"}
  ],
  "dashboard": {
    "template": "support_agent",
    "widgets": ["assigned_conversations", "open_escalations"]
  }
}
```

This is a UI projection of effective permissions, not a security token. APIs still enforce every operation. Each navigation item and widget maps to stable permission keys. A user may access a page but not every action on it.

Recommended behaviour:
- platform supplies default dashboard templates;
- tenant owner can select/arrange permitted widgets;
- a widget is returned only if its required view permission is granted;
- tenant customization cannot grant a permission;
- a limited or empty dashboard is valid.

## 8. Roles and owner safeguards

Suggested system roles are templates, not hard-coded authorization logic:
- **Owner:** tenant administration, billing and all tenant capabilities; cannot remove/demote the last active owner.
- **Administrator:** delegated tenant administration, but cannot transfer ownership or bypass protected owner controls unless explicitly granted.
- **Manager:** team-level operations and reporting.
- **Support Agent:** assigned/team conversations and approved knowledge access.
- **Analyst:** read-only permitted analytics and reporting.
- **Custom role:** tenant owner selects from the platform permission catalogue.

Safeguards:
- only an owner or appropriately delegated administrator manages members, groups and roles;
- a user cannot grant a permission they do not hold or delegate authority they do not possess;
- prevent privilege escalation by restricting role assignment to the grantor's delegable permission set;
- prevent deletion/demotion of the last active owner;
- require step-up confirmation for ownership transfer and other high-impact actions;
- audit every grant, revoke, role edit, group membership change, invitation, suspension and ownership transfer;
- changes take effect promptly; invalidate/version-bump capability caches.

## 9. Data model additions and constraints

Core authorization tables:
- `PermissionDefinition` — global immutable catalogue, stable unique key, resource, action, description, UI metadata, risk classification and version.
- `TenantRole` — tenant-owned role; system templates are copied into tenant role instances.
- `TenantGroup` — tenant-owned group.
- `TenantMembership` — relationship between global user and tenant.
- `GroupMembership` — links a tenant membership to a tenant group.
- `RolePermissionGrant` — tenant role, permission definition and scope.
- `MembershipRole` — direct role assignment to a tenant membership.
- `GroupRole` — role assignment to a tenant group.
- `NavigationDefinition` and `DashboardWidgetDefinition` — platform-managed UI metadata mapped to permission keys.
- `TenantDashboard` / widget preferences — tenant-owned presentation configuration, never an authority source.
- `AuthorizationAuditEvent` — actor, tenant, target, operation, redacted before/after diff, timestamp and correlation ID.

Use composite tenant-aware foreign keys for tenant-owned relationships, e.g. `(tenant_id, group_id)` and `(tenant_id, membership_id)`. Recommended unique constraints:
- `(tenant_id, slug)` for groups;
- `(tenant_id, role_key)` for roles;
- `(tenant_id, group_id, membership_id)` for group membership;
- `(tenant_id, role_id, permission_definition_id, scope)` for grants;
- `(tenant_id, membership_id, role_id)` for direct role assignments.

Global permission definitions contain no tenant data. Tenant-owned role/group/grant rows always carry `tenant_id`.

## 10. Permission catalogue completeness

Every protected capability must be represented in the catalogue and reviewed whenever a feature is added.

For each feature define:
1. page/view permission;
2. list/read permission;
3. create permission;
4. update permission;
5. delete/archive permission where applicable;
6. domain-specific actions (assign, reply, resolve, publish, export, connect, approve);
7. data scope;
8. API endpoints and service methods enforcing it;
9. navigation/widgets depending on it;
10. audit requirements.

CI should fail when a protected API operation or navigation entry references an unknown permission key. Avoid auto-generating broad permissions for every URL or React component.

## 11. FastAPI and AI agent boundary

DRF is the identity and tenant-context authority. It authenticates the user, resolves active tenant membership, calculates permitted capabilities, and sends a signed, short-lived internal context to FastAPI.

FastAPI must not trust arbitrary client-supplied `tenant_id`, `user_id`, role names or permission arrays. Validate internal service identity and context. Each agent tool has a separate capability requirement and constrained input schema. An LLM request cannot create a capability. Tool execution checks permission and resource scope; high-impact actions require human approval.

## 12. Cache and revocation

Cache effective permissions per `(user_id, tenant_id, membership_version)` or equivalent versioned key. Invalidate/version-bump on membership suspension/removal, group membership changes, role permission changes, direct role assignment changes and tenant status changes.

Do not rely on long-lived JWT claims as the sole source of current permissions. Re-check authoritative grants for high-risk operations. Background jobs revalidate at execution time.

## 13. MVP implementation order

1. Create global permission catalogue and tenant-owned role/group/grant models.
2. Implement tenant membership resolution and the single authorization service.
3. Seed system role templates and granular MVP permissions.
4. Add DRF permission classes and scoped queryset helpers.
5. Add capability endpoint for React navigation/dashboard rendering.
6. Add owner UI for inviting users, creating groups, assigning roles and reviewing permissions.
7. Enforce FastAPI tool capabilities and internal context validation.
8. Add audit trail, cache invalidation and authorization test matrix.
9. Add PostgreSQL RLS after application-level tenant isolation and migration strategy are tested.

## 14. Acceptance tests

- A user with no active membership cannot access a tenant.
- A grant in Tenant A never authorizes the same action in Tenant B.
- A group grant is inherited only by active memberships in that tenant's group.
- Removing a user from a group revokes that group's grants.
- Removing a role permission revokes the capability without requiring a new login.
- A user cannot assign a role containing permissions they cannot delegate.
- `own`, `assigned`, `team` and `all` scopes return only allowed records.
- Direct API calls are denied even if the React route is manually opened.
- Hidden navigation never substitutes for backend checks.
- FastAPI rejects forged or expired tenant/user/permission context.
- Agent tools cannot exceed the user's granted capabilities.
- Last active owner cannot be removed or demoted.
- Every role/group/permission change creates an audit event.
- Unknown permission keys fail CI checks.
- Tenant IDs on related rows must match through composite constraints.

## 15. Documentation references

- Django authentication and permissions: https://docs.djangoproject.com/en/5.2/topics/auth/default/
- Django custom users and permissions: https://docs.djangoproject.com/en/5.2/topics/auth/customizing/
- Django REST Framework permissions: https://www.django-rest-framework.org/api-guide/permissions/
- DRF filtering: https://www.django-rest-framework.org/api-guide/filtering/

**Core decision:** preserve Django's clear `has_perm` mental model while implementing an explicit tenant-aware API such as `user.has_tenant_perm(tenant, permission, obj=None)`. This avoids treating globally assigned Django permissions as if they were tenant-isolated.

## 16. Protected tenant ownership lifecycle

Tenant ownership is a protected relationship, not an ordinary editable role assignment.

### Invariants
- Every active tenant must have at least one active owner.
- A tenant owner cannot be removed, suspended, demoted, or deleted through ordinary tenant-member administration.
- Ordinary role/group editing cannot remove the protected owner capability from the last owner.
- Ownership transfer is a dedicated workflow, not a generic role assignment.
- Tenant deletion/closure is a separate lifecycle operation and must not be exposed as member deletion.
- Platform-level emergency intervention must be separately authorized, strongly authenticated, audited, and unavailable to ordinary tenant administrators.

Enforce the last-owner invariant in the domain service inside a database transaction with appropriate row locking. A UI-only check or a simple preflight count is not sufficient under concurrent requests. Add a database-level design safeguard where practical; because the invariant spans rows, use transactional service enforcement and consider a dedicated tenant-owner reference/constraint strategy rather than relying on a normal row CHECK constraint.

### Ownership transfer
1. Current owner initiates transfer and re-authenticates.
2. Proposed successor must have an active membership and explicitly accept.
3. Validate eligibility and ensure the tenant will retain an active owner throughout the transaction.
4. Atomically assign the successor as owner and update the previous owner's role according to the owner's explicit choice (for example, administrator or ordinary member).
5. Record immutable audit events and notify both parties.
6. Invalidate affected authorization caches and sessions/capability versions.

A recovery workflow is required if the sole owner loses account access. It must be a platform-controlled, audited support process with identity verification and dual control for high-impact changes. Support staff must not silently impersonate the owner.

## 17. Member removal and offboarding semantics

Removing a member from one tenant must remove that **tenant membership**, not delete the global user account. A user may belong to multiple unrelated tenants.

Recommended operation: `deactivate_tenant_membership(tenant, membership, actor)`.

Within a transaction:
1. Confirm the actor has `members.remove` and is allowed to manage the target membership.
2. Refuse the operation if the target is the protected owner; use the ownership-transfer process instead.
3. Mark the membership `revoked`/`inactive`, record `revoked_at` and `revoked_by`, and increment its authorization version.
4. Remove active group memberships and direct role assignments, or mark them inactive while preserving historical auditability.
5. Revoke tenant-scoped sessions/refresh tokens and invalidate cached effective permissions.
6. Invalidate pending invitations and tenant-specific API credentials associated with that membership.
7. Reassign or queue review of assigned conversations, escalations, scheduled work and other owned operational records; do not silently delete them.
8. Cancel or revalidate queued jobs initiated by that member before execution.
9. Emit an audit event and notify the appropriate tenant administrators.

After revocation:
- the member immediately loses access to that tenant's APIs and UI;
- their access to other tenants remains unchanged;
- historical conversations, messages, audit records and business records remain owned by the tenant and follow retention policy;
- personal data is retained, anonymized or erased only under the applicable retention/legal process, not as an automatic side effect of membership removal.

Use explicit membership states such as `invited`, `active`, `suspended`, `revoked`, and `expired`, with allowed state transitions. Re-inviting a former member should create a new invitation or reactivate membership only through an audited flow; do not silently restore old privileges.

## 18. Where authorization checks belong

Do not put the entire authorization engine in Django middleware. Middleware is appropriate for establishing request context, not for deciding every resource/action permission.

Recommended request path:

1. **Authentication middleware/authentication class:** authenticate the principal.
2. **Tenant context resolver:** resolve the requested tenant from a trusted route/domain/context, verify the user has an active membership, and attach `request.tenant` and `request.membership`. A client-supplied tenant identifier is only a selector; it is never proof of access.
3. **DRF permission class:** perform endpoint-level permission checks using the central authorization service, for example `HasTenantPermission("conversations.reply")`.
4. **Queryset scope helper/filter backend:** apply tenant filtering and `all`/`team`/`assigned`/`own` constraints to list and search results.
5. **Object-level check:** verify the specific object belongs to the active tenant and the membership has the required action and scope.
6. **Domain/service layer:** repeat critical authorization and invariant checks for sensitive state changes, internal calls and non-HTTP entry points. Avoid duplicating policy logic; call the same authorization service.
7. **Database constraints/RLS:** use composite tenant-aware foreign keys and consider PostgreSQL row-level security as defence in depth, not as a substitute for application authorization.

DRF's `has_object_permission` is not automatically applied to every row in list responses, and creation has no existing object to check. Therefore list querysets must be scoped explicitly, and create operations must validate permission and tenant ownership in the serializer/service or `perform_create` path.

### Suggested code shape

```python
class HasTenantPermission(BasePermission):
    permission_key = None

    def has_permission(self, request, view):
        return authorization.has_permission(
            user=request.user,
            tenant=request.tenant,
            membership=request.membership,
            permission=self.permission_key,
        )

    def has_object_permission(self, request, view, obj):
        return authorization.has_permission(
            user=request.user,
            tenant=request.tenant,
            membership=request.membership,
            permission=self.permission_key,
            obj=obj,
        )
```

This is illustrative pseudocode. The production implementation should use explicit permission keys per action and should not infer all read/write behaviour solely from HTTP verbs.

## 19. Middleware and permission-service responsibilities

| Component | Responsibility | Must not do |
|---|---|---|
| Authentication | Identify the user/service principal | Decide tenant resource access by itself |
| Tenant context middleware/resolver | Resolve active tenant and membership | Trust a raw tenant ID without membership validation |
| Central authorization service | Evaluate permission grants and scope | Depend on frontend-supplied roles or permissions |
| DRF permission class | Apply endpoint/action permission | Replace queryset filtering |
| Queryset scope helper | Restrict list/search results | Grant actions or mutate records |
| Domain service | Enforce critical business invariants | Reimplement a separate permission system |
| PostgreSQL constraints/RLS | Prevent inconsistent/cross-tenant data access | Replace application-level authorization and audit |

FastAPI, workers and scheduled jobs must call the same policy contract using authenticated service context and explicit tenant/actor identity. They must not rely on Django request middleware or thread-local tenant state.

## 20. Owner wording to confirm

The phrase “owner cannot be deleted or charged” needs confirmation before finalizing the product rule. If “charged” means billed money, subscription billing must be modelled separately from owner protection. If the intended meaning is “changed” or “demoted”, the protected ownership invariants above cover that case.
