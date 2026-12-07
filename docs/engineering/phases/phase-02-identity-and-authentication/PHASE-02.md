
# PHASE 2 — IDENTITY AND AUTHENTICATION

**Objective:** Provide secure authentication and account lifecycle management.

**Status:** Planned. Not started. Prepared 2026-12-06, after Phase 1 closure (`../phase-01-django-project-foundation/PHASE-01.md`).

Each task follows `CLAUDE.md` section 4: source check (Amos packs and Context7), test plan, tests in the red state, a proposal in `docs/engineering/proposals/task-2.0x-proposal.md`, owner approval, owner incorporation, and verification. Approved records go into `phase-02-spec.md` when a task closes, and the proposal file is then removed.

### Start-up checklist (before Task 2.01)

- [ ] Merge the Phase 1 work into `main`. Phase 1 is on unmerged task branches; `phase-1-completed` is pushed as a pull-request branch. Phase 2 branches start from `main` (`CLAUDE.md` section 9).
- [ ] Confirm the Task 1.04 timestamp assumption (`created_at` and `updated_at` declared on `User`, not inherited from `BaseModel`). See `../phase-01-django-project-foundation/phase-01-spec.md`.
- [ ] Confirm Task 1.04 as Completed. The Phase 1 closure set it; the owner has not confirmed it separately.
- [ ] Rotate the Terraform and amos-remote tokens that were printed in a session transcript, and move them from the local `.mcp.json` to environment variables.
- [ ] Assign Jira IDs if the team uses them. None have been provided, so the Jira column stays `—`.

### Open decisions to take in Phase 2

| ID | Decision | Needed by |
|---|---|---|
| D-2.01 | Authentication mechanism, token or session strategy, expiry, refresh, revocation, logout, device and session rules, secure storage | Task 2.01. Blocks 2.03, 2.04 and 2.09 |
| R1 | Response envelope: keep `{"detail", "code"}`, or adopt the Amos `ok` / `message` / `results` shape (`CLAUDE.md` section 3 lists this as open) | Task 2.01 or 2.08 |
| R2 | Unauthenticated status: 403 under `SessionAuthentication` (current), or 401 with a `WWW-Authenticate` header | Task 2.01 |
| D-2.09 | Google sign-in approach: backend ID-token verification (preferred) or django-allauth | Task 2.09 |
| DEP | New dependencies for Task 2.09: `google-auth`, and `requests` if its default transport is used. Neither is in the approved stack, so each needs owner approval | Task 2.09 proposal |
| AUDIT | The `audit` app is created in Phase 2. This un-skips the audit check in `core/tests/test_app_structure.py` | First audit writer |
| ACCOUNTS | The `accounts` app is created for sign-in provider links (`SocialAccount`) and sessions | Task 2.09 |

**Suggested order:** 2.01, then 2.02 and 2.03, then 2.04 to 2.08, then 2.09. Task 2.09 comes last because it needs the Task 2.01 token or session decision and normal login (2.03).

### Task 2.01 — Authentication architecture

Define:

- Authentication mechanism.
- Token or session strategy.
- Token expiry.
- Refresh behaviour.
- Revocation.
- Logout behaviour.
- Device/session considerations.
- Secure storage expectations.

### Task 2.02 — Registration

Tests must cover:

- Valid registration.
- Invalid registration.
- Duplicate identifiers.
- Required fields.
- Password validation.
- Account status.
- Validation responses.

### Task 2.03 — Login

Tests must cover:

- Valid credentials.
- Invalid credentials.
- Inactive accounts.
- Invalid account state.
- Token or session creation.
- Rate-limiting requirements.

### Task 2.04 — Logout and token revocation

Test:

- Valid logout.
- Invalid token.
- Repeated logout.
- Revoked token behaviour.
- Expired credentials.

### Task 2.05 — Password management

Implement approved workflows for:

- Password change.
- Password reset request.
- Secure reset token.
- Token expiry.
- Token reuse prevention.
- Password validation.

### Task 2.06 — Email verification

Define and implement:

- Verification token.
- Expiry.
- Resend behaviour.
- Verified status.
- Duplicate requests.
- Invalid token handling.

### Task 2.07 — Account lifecycle

Implement:

- Account activation.
- Account deactivation.
- Account suspension where required.
- Profile updates.
- Account status validation.

### Task 2.08 — Authentication APIs

Implement approved endpoints and contracts for:

- Registration.
- Login.
- Logout.
- Refresh.
- Password change.
- Password reset.
- Email verification.
- Profile retrieval.
- Profile update.

### Task 2.09 — Google sign-in (moved from Phase 1 as Task 1.09)

Moved by project-owner decision. It runs after normal login (Task 2.03) and the Task 2.01 decision, because Google sign-in must plug into the approved session or token strategy.

Define:

- Sign-in approach: Google ID-token verification on the backend (preferred) or django-allauth socialaccount. Decision needed before design.
- Social account link model: provider, provider subject (Google `sub`), user foreign key, unique on provider and subject. Lives in the `accounts` app.
- Account linking rules: no automatic linking to an existing password account by email unless the owner approves the takeover risk.
- Token verification: issuer, audience (client ID), expiry, and `email_verified`.
- Client ID stored in configuration; any client secret stored in the secrets manager, never in code.
- Relationship to the token strategy (Task 2.01). Depends on that decision.
- Frontend sign-in flow (Task 10.03 consumes it).

Required tests:

- Valid Google ID token creates or signs in the linked user.
- Wrong audience, wrong issuer, expired token, and unverified email are rejected.
- A forged or altered token is rejected.
- Existing password account is not linked by email without approval.
- Unauthenticated and inactive-user cases.
- Sign-in events are audited without storing tokens.

### Phase 2 acceptance criteria

- Authentication tests pass.
- Passwords are securely handled.
- Tokens or sessions follow approved lifecycle rules.
- Invalid and expired credentials are rejected.
- Authentication is ready for tenant-aware enforcement.

