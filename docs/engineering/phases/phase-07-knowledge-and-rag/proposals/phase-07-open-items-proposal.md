# Phase 7 open items: decisions and RED tests (proposal)

Status: PROPOSAL, awaiting project-owner approval. Nothing in `backend/app/` or `ai/src/` was changed. All new files are tests.
Branch: `phase-07`. Scope: every item still open in `docs/engineering/task-status.md` for Phase 7, plus the 7.02b gaps.
Process: CLAUDE.md section 4 (RED tests first, then proposal). Decisions follow the owner's instruction "do the best you recommend", so each open decision below is the recommended option.

## 1. Test runs (actual results)

| Command | Collected | Passed | Failed | Errors | Failure reason |
|---|---|---|---|---|---|
| `scripts/run-backend-tests.ps1 knowledge/tests/test_domain_verification.py knowledge/tests/test_domain_check_client.py --no-cov -q` | 40 | 0 | 40 | 0 | 404 on new routes; `LookupError` for missing model; `ImportError` for `knowledge.domain_check_client` and `knowledge.verification` |
| `scripts/run-ai-tests.ps1 tests/unit/test_domain_check.py tests/unit/test_chunk_hard_wrap.py tests/unit/test_embedding_input_guard.py --no-cov -q` | 29 | 2 | 20 | 7 | `ModuleNotFoundError: src.modules.knowledge.verification` (16 failed in the domain file, plus 7 errors in its route fixtures); `RecursionError` (2, the 7.04 defect); hard-wrap piece over the bound (1); no guard (1, the 7.05 gap) |

The 2 passing AI tests are guards that must still pass after the fix: `test_hard_wrap_loses_no_words` and `test_text_at_the_input_ceiling_is_sent`.
The AI run took about 3m45s, mostly the two recursion tests.

## 2. Decisions (recommended option adopted)

| # | Open item (source) | Decision | Test that pins it |
|---|---|---|---|
| D-7.02b | Domain verification (V1–V10 in `task-7.02b-domain-verification-proposal.md`) | Adopt every recommended default. V8 (new modules) is a deviation the owner must still accept when approving the 7.02b proposal. | Section 3 below and the 7.02b files |
| D-7.04 | `_hard_wrap` recursion (`task-status.md` 7.04) | Owner-applied fix: split on whitespace while the estimate stays within the bound; split a single over-long word by characters at the bound. Pieces must never exceed the bound, and no words may be lost. | `ai/tests/unit/test_chunk_hard_wrap.py` (4 tests) |
| D-7.05 | `MAX_INPUT_TOKENS` unused (`task-status.md` 7.05) | Add a pre-send guard. It uses the same estimate as the chunker, `len(text) // TOKEN_CHARS`, against `MAX_INPUT_TOKENS`. The refusal is terminal and happens before any provider call. | `ai/tests/unit/test_embedding_input_guard.py` (2 tests) |
| D-7.09-org | Integer org id in source purge message (`task-status.md` 7.09) | **Closed.** The current code sends `str(public_id)`, and the existing tests assert it: `backend/app/knowledge/tests/test_purge.py` lines 163 and 203, both passing. No new test needed. Owner to update the status row. | Existing `test_purge.py` |
| D-7.09-grant | AI application role needs DELETE on budget tables | **Blocked, no test yet.** The grants depend on the RR-A dedicated RLS database role, which the owner has not signed off (`phase-07-consolidated-proposal.md` line 790 and Appendix F.4). A test now would need a role that does not exist. Once RR-A is approved, add an integration test that checks `has_table_privilege` for the AI role. | None yet |
| D-strip_cdata | lxml `strip_cdata` warning (`task-status.md` 7.03) | Add the narrow ignore to `ai/pyproject.toml` `filterwarnings`, as the owner's status note recommends. The per-test marker can then be removed. Config only; not a dependency. | Existing HTML test; no new test |
| D-spec | Missing `phase-07-spec.md` (CLAUDE.md section 9) | Not written in this change. It records approved decisions, so it should be drafted from `phase-07-consolidated-proposal.md` after the owner approves this proposal. | None |
| D-legal | 7.02 legal review gate | Owner action. No code or test can clear it. Live website sources stay disabled until it is closed. | None |

## 3. Gap tests added for 7.02b

Backend, appended to `backend/app/knowledge/tests/test_domain_verification.py`:
- empty domain is refused by the database (constraint `kdomver_domain_present`);
- a malformed domain name returns 400;
- anonymous callers get 401/403 on read, start and check, and no row is created;
- restarting after 3 checks resets attempts to 0 and issues a new token;
- a verified domain is not re-checked, and stays verified after its token expires (V7).

Backend, new file `backend/app/knowledge/tests/test_domain_check_client.py` (no database, no Redis):
- the request is a POST to the AI route, signed with the shared canonical string;
- the request uses the configured timeout (`KNOWLEDGE_DOMAIN_CHECK_TIMEOUT_S`, default 15);
- redirects are never followed;
- a valid answer is returned; an answer over the size cap, not JSON, or with a non-boolean `verified` is `DomainCheckUnavailable`;
- a timeout and a refused connection are `DomainCheckUnavailable`.

AI, appended to `ai/tests/unit/test_domain_check.py`:
- a token file of exactly 1024 bytes is read; 1025 bytes is `too_large`;
- a domain that is not a hostname is `unsafe` (this pins the `validate_allowlist` error type the checker relies on);
- the route fetches with `settings.ingest_per_request_timeout_s`.

## 4. Still not done (and why)

- **Makemigrations check:** `makemigrations --check` is not run because the 7.02b model and migration are not incorporated yet.
- **Execution route regression:** the existing execution-route suite must be re-run after the signature checks move to `signed_request.py`. This is part of incorporation.
- **D-7.09-grant:** blocked on RR-A (see table).
- **D-spec and D-legal:** see table.

## 5. Owner decisions needed

1. Approve or reject each decision in section 2.
2. Approve the V8 deviation (new modules) for 7.02b.
3. Confirm that D-7.09-org is closed, so the status row can be updated.
4. Give RR-A sign-off, which unblocks D-7.09-grant.
5. Confirm that the phase-07 spec should be drafted after approval.

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
