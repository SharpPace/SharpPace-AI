
# PHASE 7 — KNOWLEDGE AND RAG

**Objective:** Enable agents to retrieve trusted organisation-specific information.

### Task 7.01 — Source ingestion design

Define ingestion for:

- Website pages.
- Uploaded documents.
- Manually entered content.

### Task 7.02 — Website ingestion security

Implement safeguards for:

- SSRF.
- Private and internal IP addresses.
- Redirect validation.
- Domain allowlisting.
- URL validation.
- File-size limits.
- Crawl depth.
- Request limits.
- Timeouts.
- Malicious content.
- Untrusted instructions embedded in source content.

### Task 7.03 — Document extraction

Support approved document types and define:

- File validation.
- Extraction.
- Error handling.
- Text normalisation.
- Metadata extraction.

### Task 7.04 — Content chunking

Define:

- Chunk size.
- Overlap.
- Metadata.
- Source references.
- Versioning.
- Deduplication.

### Task 7.05 — Embeddings

Define:

- Embedding provider.
- Embedding dimensions.
- Model version.
- Storage.
- Reprocessing.
- Failure handling.

### Task 7.06 — Vector retrieval

Implement:

- Tenant-scoped retrieval.
- Knowledge-base filters.
- Similarity search.
- Metadata filters.
- Retrieval limits.
- Source attribution.

### Task 7.07 — Retrieval quality

Test:

- Relevant queries.
- Irrelevant queries.
- Empty knowledge bases.
- Cross-tenant retrieval.
- Outdated sources.
- Duplicate content.
- Missing source references.

### Task 7.08 — Grounded response generation

Require the agent to:

- Use retrieved evidence.
- Avoid inventing business policies.
- Communicate uncertainty.
- Escalate unsupported questions.
- Preserve source traceability where appropriate.

### Task 7.09 — Manual refresh workflow

Implement the MVP manual refresh process.

Scheduled crawling is outside the initial MVP unless separately approved.

**Approved design (purge, 2026-12-10):** `docs/engineering/phases/phase-07-knowledge-and-rag/proposals/task-7.09-purge-proposal.md`.

- Django enqueues `knowledge.purge` with one scope per message (`source`, `document`, `organisation`), carrying public UUIDs only. Fixes the integer-id defect in source archive.
- `delete_document` and `purge_organisation` added in `services.py`; `delete_expired_files` sweep added in `tasks.py` (documents only).
- AI `purge.py` deletes per scope under RLS. Organisation purge also deletes budget rows; the AI role needs `DELETE` on the budget tables (security boundary, approved).
- Reconciler keys on source id, not source version, so in-flight ingestion is not deleted. An empty active set deletes all of the organisation's rows and logs an alert above 100 removals.
- Out of scope: document-delete HTTP route, reconciler beat schedule, archived-source file expiry.

### Phase 7 acceptance criteria

- Approved source types can be ingested.
- Retrieval is tenant-isolated.
- Sources are traceable.
- Retrieval tests pass.
- Unsupported questions are handled safely.

## Tasks moved from Phase 4

Moved from Phase 4 by decision OB-1 (`docs/engineering/phases/phase-04-core-business-domain/phase-04-consolidated-proposal.md` §1). Task numbers are unchanged for traceability. These tasks are not yet scheduled for implementation in this phase; the knowledge models are built here as part of Phase 7.

### Task 4.04 — Knowledge base

Define:

- Knowledge base.
- Organisation.
- Name.
- Description.
- Status.
- Ownership.
- Timestamps.

### Task 4.05 — Knowledge sources

Define supported source types:

- Website.
- Document.
- Manually entered content.

Track:

- Source identity.
- Original location.
- Processing status.
- Refresh status.
- Last successful processing.
- Error information.
- Ownership.

### Task 4.06 — Document management

Define:

- Document metadata.
- File reference.
- File type.
- File size.
- Processing state.
- Upload owner.
- Storage reference.
- Retention requirements.

### Task 4.07 — Knowledge processing records

Track:

- Processing job.
- Source.
- Processing version.
- Extraction status.
- Chunking status.
- Embedding status.
- Failure reason.
- Completion time.

## Tasks moved from Phase 5

Moved from Phase 5 by decision P5-S1 (`docs/engineering/phases/phase-05-core-rest-api/phase-05-consolidated-proposal.md` §1, P5-S1). Task numbers are unchanged for traceability.

### Task 5.06 — Knowledge APIs

Implement:

- Create knowledge base.
- Retrieve knowledge base.
- Add source.
- Upload document.
- List sources.
- Refresh source.
- Retrieve processing status.
- Remove source.

---

## Approved decisions: Phase 7 open items (2026-12-10)

Source: `docs/engineering/proposals/phase-07-open-items-proposal.md` (approved by the project owner). Each item below is a decision of record. Code changes are owner-incorporated.

- **7.02b Domain verification:** proposal approved by the owner on 2026-12-10. Recommended defaults V1–V10 adopted, including V8 (new modules, a deviation from the one-views-file pattern) and V7 (no expiry after verification, residual risk accepted). Code is owner-incorporated; the migration is generated and checked by the owner. Proposal and RED tests: `task-7.02b-domain-verification-proposal.md`.
- **7.03 `strip_cdata`:** narrow ignore added to `ai/pyproject.toml` `filterwarnings`. The per-test marker remains.
- **7.04 `_hard_wrap`:** owner-applied fix (split on whitespace within the bound; split one over-long word by characters). RED: `ai/tests/unit/test_chunk_hard_wrap.py`.
- **7.04 and 7.05 fixes (approved 2026-12-11):** proposal `docs/engineering/phases/phase-07-knowledge-and-rag/proposals/task-7.04-7.05-fixes-proposal.md`. Adds shared `ai/src/modules/knowledge/tokens.py`; replaces `chunk.py` (progress-guaranteed hard wrap; overlap tail dropped for oversize units) and `bedrock.py` (input guard). Owner incorporates.
- **7.05 input guard (amended):** terminal refusal before any provider call when `len(text) > MAX_INPUT_TOKENS * TOKEN_CHARS`. The earlier `//` form did not refuse 32,769 characters. RED: `ai/tests/unit/test_embedding_input_guard.py`.
- **7.09 org id:** closed. Covered by `backend/app/knowledge/tests/test_purge.py`.
- **7.09 budget grants:** open. Blocked on RR-A owner sign-off (consolidated proposal Appendix F.4).
- **Phase 7 spec:** `phase-07-spec.md` still to be drafted from the consolidated proposal.
- **7.02 legal gate:** open. Live website sources stay disabled until it closes.
