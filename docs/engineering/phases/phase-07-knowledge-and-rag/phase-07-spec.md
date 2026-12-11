# Phase 7 — Knowledge and RAG: specification record

Status: **APPROVED by the project owner** (2026-12-11). This file is the owning record for Phase 7 decisions (CLAUDE.md §9). Code detail lives in the consolidated proposal, not here. Task status lives only in `docs/engineering/task-status.md`.

Sources this record is drawn from:
- `docs/engineering/phases/phase-07-knowledge-and-rag/PHASE-07.md` (scope and acceptance criteria)
- `docs/engineering/proposals/phase-07-consolidated-proposal.md` (owner-reviewed decisions P7-G1, P7-D1–D3, RR-A, RR-B, P7-OD1–OD10, slices, checkpoints)
- `docs/engineering/proposals/phase-07-open-items-proposal.md` (approved 2026-12-10)
- `docs/engineering/phases/phase-07-knowledge-and-rag/proposals/task-7.02b-domain-verification-proposal.md` (approved 2026-12-10)
- `docs/engineering/phases/phase-07-knowledge-and-rag/proposals/task-7.04-7.05-fixes-proposal.md` (approved 2026-12-11)

The consolidated proposal was read by outline and by its decision tables, not line by line. Where this draft summarises a design default, the consolidated proposal is the authority.

## 1. Delivery slices

| Slice | Scope | Release gate | State |
|---|---|---|---|
| **A** | 4.04–4.07, 5.06, 7.01, 7.03–7.09 (document and manual sources) | Cross-tenant isolation gate (including RLS), `EXPLAIN` HNSW test at 10k rows, purge and reconciler test, golden eval green | Code incorporated; full AI suite green (429 passed, 2 skipped); backend green (1,444 passed, 1 xfailed) as of the last full run. The 7.09 budget-grant item is still open (section 5). |
| **B** | 7.02 website crawl, domain verification, `robots.txt`, IP-pinned transport, egress policy | Slice A merged; SSRF and DNS-rebinding suite green; crawl-policy legal review complete | Slice B.1 (URL policy, pinned crawl) and Option A wiring incorporated. Domain verification (7.02b) approved, owner incorporating. **Blocked on the legal review.** Live website sources stay disabled until it closes. |

## 2. Owner decisions of record

| Ref | Decision | Recorded in |
|---|---|---|
| P7-G1 | One consolidated proposal per phase, incorporated task by task. | CLAUDE.md §4 |
| P7-D1 | Embeddings: Amazon Bedrock Titan Text Embeddings V2 (`amazon.titan-embed-text-v2:0`), 1024 dimensions, behind the `EmbeddingProvider` protocol. | Consolidated §1 |
| P7-D2 | Background runtime: Celery + Redis (Option 1). Lambda + SQS retired for the MVP. Redis `/0` broker, `/1` nonces and cache. | Consolidated §0, §1; `CLAUDE.md` §3 open decision closed |
| P7-D3 | The AI service owns the vector store (`knowledge_chunk`, `chunk_embedding`) with SQLAlchemy 2.0 async, Alembic and pgvector. | Consolidated §1 |
| RR-A | Tenant isolation in three layers: `organisation_id` with mandatory filters, PostgreSQL RLS under a dedicated DB role with no access to Django tables, and cross-tenant release-gate tests. | Consolidated §0, §1; the role is still pending sign-off (section 5) |
| RR-B | Portability through strict ports (`LLMProvider`, `EmbeddingProvider`, Django `STORAGES`, Celery). Azure and GCP adapters can follow later. | Consolidated §1 |
| P7-OD4 | Internal HMAC: Phase 6 canonical string and the single `AI_INTERNAL_TOKEN`, plus a Redis nonce store (Option A). Per-direction keys and query signing are deferred. | Consolidated §0, §3; open-items decision |
| P7-OD1–OD10 | Storage keys, DB role, permissions (`knowledge.create` added), manual content as a document, chunking (about 600 target tokens, 15% overlap, under 8,192 tokens), HNSW and lexical index, retrieval limits, grounded generation with `cited` / `partial` / `no_source` statuses, website crawl policy. | Consolidated §3 |
| D-7.02b | Domain verification: HTTPS token file at `/.well-known/sharppace-verify.txt`, checked by the AI service through the pinned fetcher. Each allowed domain is verified separately. Verification does not expire (accepted residual risk). New modules `views_verification.py` and `verification.py` (deviation accepted). | `task-7.02b-domain-verification-proposal.md`, approved 2026-12-10 |
| D-7.04 | Chunker: progress-guaranteed hard wrap; overlap tail dropped when a large unit would exceed the ceiling. | `task-7.04-7.05-fixes-proposal.md`, approved 2026-12-11 |
| D-7.05 | Embeddings: terminal input guard before any provider call, at `len(text) > MAX_INPUT_TOKENS * TOKEN_CHARS`. The earlier `//` form was amended because it did not refuse 32,769 characters. | Same proposal, section 2 |
| D-7.09-org | Purge messages carry `str(public_id)`, not an integer. Closed; asserted by `test_purge.py`. | `phase-07-open-items-proposal.md` |
| D-strip_cdata | Narrow `filterwarnings` ignore for the lxml `strip_cdata` warning, in `ai/pyproject.toml`. | `phase-07-open-items-proposal.md` |

## 3. Task status

The authoritative status is `docs/engineering/task-status.md`. This summary matches it on the date above.

| Task | Title | State |
|---|---|---|
| 7.01 | Source ingestion design | Verified |
| 7.02 | Website ingestion security | Slice B.1 and Option A wiring verified; domain verification (7.02b) approved, owner incorporating; legal gate open |
| 7.03 | Document extraction | Verified; lxml warning handled by D-strip_cdata |
| 7.04 | Content chunking | Verified; recursion defect fixed by D-7.04 (owner incorporated) |
| 7.05 | Embeddings | Verified; input guard added by D-7.05 (owner incorporated) |
| 7.06 | Vector retrieval | Verified |
| 7.07 | Retrieval quality | Verified |
| 7.08 | Grounded response generation | Verified |
| 7.09 | Manual refresh workflow | Verified; org-id defect closed; AI-role budget-table grants open |

## 4. Acceptance criteria

The acceptance criteria are those in `PHASE-07.md`. Phase 7 is complete only when all of the following hold:

1. Slice A gate: cross-tenant isolation (including RLS with `WHERE` omitted), HNSW `EXPLAIN` on 10k+ rows, purge and reconciler, and golden eval are all green.
2. Slice B gate: the SSRF and DNS-rebinding suite is green, and the crawl-policy legal review is complete.
3. Every task in section 3 reads "Verified" in `task-status.md`.
4. The AI-role grants for budget tables (7.09) are signed off under RR-A and tested.

## 5. Open items

| Item | Blocking | Owner action |
|---|---|---|
| 7.09 AI DB role DELETE grants on budget tables | RR-A dedicated role sign-off (consolidated Appendix F.4) | Sign off RR-A |
| 7.02 crawl-policy legal review | Slice B release gate | Complete the legal review |
| 7.02b migration `0004_domain_verification` | Owner incorporation (fixed in place on 2026-12-11) | Confirm `makemigrations --check` is clean and the full backend suite is green |
| Checkpoint: pgvector 0.8+ `iterative_scan` on each target managed Postgres | Before listing each cloud as supported | Confirm per provider |
| Checkpoint: Titan V2 throughput benchmark | Calibrates `ingest_max_chunks_per_source` before 7.05 is used in production | Run the benchmark |
| Consolidated proposal Appendix B items: 0001 initial migration, RED test files at each task's incorporation, AI reconciler task | Authored at each task's incorporation, not in this file | Track in incorporation steps |

## 6. Approval

Approved by the project owner on 2026-12-11.
