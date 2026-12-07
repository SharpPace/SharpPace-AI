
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

### Phase 7 acceptance criteria

- Approved source types can be ingested.
- Retrieval is tenant-isolated.
- Sources are traceable.
- Retrieval tests pass.
- Unsupported questions are handled safely.

