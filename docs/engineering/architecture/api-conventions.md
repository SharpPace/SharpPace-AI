# API conventions

Status: Phase 5 (Task 5.01). Approved in docs/engineering/phases/phase-05-core-rest-api/phase-05-consolidated-proposal.md.

## URLs
- Every API route is under `/api/v1/`. Health probes stay unversioned.
- Resource names are plural and lower-case with hyphens in route names (`organisation-member-detail`).
- Actions on one resource are `POST` sub-paths (`.../suspend/`, `.../revoke/`). Non-CRUD state changes use `POST`.

## Success responses
- Plain serializer data. No `ok` or `message` wrapper (P5-E1).
- Create returns `201` with the new object. Update returns `200` with the object. Remove, revoke and detach return `204`.
- Lists are paginated with `StandardPagination`: `count`, `next`, `previous`, `results`. The member list is an exception: a plain array (3.14, D3).

## Error responses
- Domain errors (`core/exceptions.py`) return `{"detail": "<safe message>", "code": "<code>"}`.
  - `400` `validation_error`: business validation, or an invalid state transition (approved 4.03 behaviour).
  - `403` `permission_denied`: caller is in the tenant but the rule refuses.
  - `404` `not_found`: missing, or belongs to another tenant. Same response for both (no existence leak).
  - `409` `conflict`: uniqueness clash, or a state that blocks the action (last owner, system role edit, duplicate key).
- DRF's own errors return `{"detail": "..."}` only. Permission denial by the permission classes is one of these.
- Field validation errors return DRF's default field-to-messages object with `400`.
- Unauthenticated requests return `403` (R1).
- Throttled requests return `429`.

## Status codes
| Situation | Code |
|---|---|
| Created | 201 |
| Updated | 200 |
| Removed, revoked, detached | 204 |
| Invalid input | 400 |
| Not signed in | 403 |
| Signed in, no permission | 403 |
| Other tenant, or missing | 404 |
| Conflict or blocked state | 409 |
| Throttled | 429 |
| Write to a read-only resource | 405 |

## Tenant scoping
- The active organisation comes from the request (`X-Organisation-ID` or session), never from the body.
- Querysets filter by organisation first, then by the caller's scope (`TENANT`, `OWN`, `ASSIGNED`).
- Related objects in a request are looked up inside the same tenant.

## Filtering and sorting
- Phase 5 lists have a fixed default order per endpoint. No query-string filters or sorting are offered yet.
- When a list needs filters, add a `FilterSet` on the view and list the allowlisted fields in the endpoint's section here.

## Permissions
- Each action names one permission key from the catalogue (`permissions/catalogue.py`).
- Object checks run after the queryset is scoped, so a foreign object is 404 before the permission rule runs.
- Sensitive permissions (`permissions.assign`, `roles.assign`, `billing.*`) are not delegable (C-4).

## Rate limiting
- Unsafe methods on Phase 5 endpoints use `TenantWriteThrottle` (`core/throttles.py`), scope `tenant_write`, rate `60/min` per user per tenant (O-5).
- Login, password and verification endpoints keep their own scopes (2.03 to 2.06).

## Audit
- Writes record a domain or authorization audit event. Payloads contain no secrets and no message content.
- Audit reads are read-only and filtered as described in Task 5.11.
