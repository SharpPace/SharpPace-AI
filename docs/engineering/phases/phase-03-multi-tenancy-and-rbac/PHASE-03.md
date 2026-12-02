
# PHASE 3 — MULTI-TENANCY AND RBAC

**Objective:** Establish strict organisation isolation and role-based access control.

This is a critical architectural phase.

### Task 3.01 — Organisation model

Define:

- Organisation identity.
- Organisation name.
- Slug or unique identifier.
- Status.
- Subscription or plan relationship if required.
- Creation and update timestamps.
- Ownership relationship.
- Constraints and indexes.

### Task 3.02 — Organisation membership

Define:

- User relationship.
- Organisation relationship.
- Membership status.
- Invitation status.
- Join date.
- Membership role relationship.
- Unique membership constraints.

### Task 3.03 — Organisation invitations

Define:

- Invitation token.
- Invited email.
- Inviter.
- Target organisation.
- Expiry.
- Acceptance.
- Revocation.
- Duplicate invitations.

### Task 3.04 — Permission catalogue

Establish a centrally controlled permission catalogue.

Define:

- Permission identifier.
- Description.
- Application module.
- Action.
- Resource.
- Platform or tenant scope.

Permissions must not be arbitrary strings scattered throughout the application.

### Task 3.05 — Roles

Define:

- System roles.
- Tenant-defined roles.
- Role descriptions.
- Role status.
- Role-permission relationships.
- Role assignment restrictions.

### Task 3.06 — Role assignments

Define:

- User.
- Organisation.
- Role.
- Assignment status.
- Assignment history.
- Assignment constraints.

### Task 3.07 — Permission scopes

Implement the agreed scope model:

- Own resources.
- Assigned resources.
- Team resources.
- Organisation-wide resources.

Every scope must be enforced server-side.

### Task 3.08 — Platform administration

Define platform-level administrative capabilities separately from tenant-level permissions.

Do not automatically grant platform administrators ordinary tenant access.

### Task 3.09 — Tenant-aware querysets and managers

Implement reusable tenant filtering.

Every tenant-owned query must enforce the correct organisation boundary.

### Task 3.10 — Tenant resolution

Define how the current organisation is resolved for each authenticated request.

Never trust an arbitrary tenant identifier supplied by the frontend without server-side membership and permission validation.

### Task 3.11 — Permission enforcement

Implement:

- API-level permission checks.
- Object-level permission checks.
- Service-level permission checks.
- Ownership validation.
- Scope enforcement.
- Administrative exceptions where explicitly approved.

### Task 3.12 — Owner protection

Implement protection for organisation ownership.

Consider:

- Last active owner.
- Owner transfer.
- Owner removal.
- Owner suspension.
- Organisation closure.

Do not allow an organisation to become ownerless through ordinary administrative actions.

### Task 3.13 — Tenant isolation tests

Test:

- Cross-tenant list access.
- Cross-tenant object retrieval.
- Cross-tenant modification.
- Cross-tenant deletion.
- Forged tenant identifiers.
- Missing membership.
- Suspended membership.
- Revoked membership.
- Insufficient role permissions.
- Scope violations.
- Last-owner protection.

### Task 3.14 — Tenant-aware authentication APIs

Implement organisation selection and membership-aware API behaviour.

### Phase 3 acceptance criteria

- Tenant isolation tests pass.
- RBAC tests pass.
- Resource ownership is enforced.
- Scope rules are enforced.
- Cross-tenant access is rejected.
- Organisation ownership protections work.
- No critical permission bypass remains.

