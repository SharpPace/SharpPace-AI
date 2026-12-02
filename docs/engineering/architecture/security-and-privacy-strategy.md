# SharpPace MVP — Security, Privacy and Test Strategy

**Work item:** SHARP-21  
**Version:** 1.0  
**Status:** Baseline strategy for review and implementation  
**Product:** SharpPace — AI Business Operations Agent Platform  
**Initial MVP:** Customer-support and enquiry-handling agent for e-commerce and online retail SMEs

> This document defines the minimum security, privacy and quality baseline for the MVP. It is not a claim of regulatory certification, completed security assurance, or proof that the controls have already been implemented. Controls must be implemented, tested and evidenced in their respective engineering work items before a live-customer pilot.

## 1. Purpose and architecture context

SharpPace is a multi-tenant AI platform. The initial architecture is:

- **Frontend:** React, JavaScript/JSX and MUI.
- **Core platform:** Django + Django REST Framework (DRF), owning identity, organisations, tenant membership, roles, agent configuration, knowledge metadata, conversations, audit records and core business data.
- **AI runtime:** FastAPI + LangGraph, owning AI workflow execution, retrieval orchestration and permitted tool calls.
- **Data:** PostgreSQL, with pgvector only where retrieval design requires it. Redis/Celery may be added for justified asynchronous workloads.
- **Service boundary:** DRF authenticates the user, resolves tenant context and authorises the request before calling FastAPI. FastAPI receives validated context and an explicit permission scope over an authenticated internal service boundary.

## 2. Security principles

1. **Tenant isolation by default:** every tenant-owned record and operation is scoped to a verified tenant. Never trust a tenant ID supplied only by the browser or model.
2. **Server-side authorisation:** enforce authentication, role permissions and object-level access in backend services. Frontend visibility is not a security control.
3. **Least privilege:** users, services, agents and tools receive only the permissions required for the current operation.
4. **Deny by default:** unknown tools, unsupported actions, missing context and failed authorisation are rejected safely.
5. **Human control:** sensitive or state-changing business actions are not autonomous in the MVP. Future capabilities require a separately approved design, explicit staff confirmation and an audit trail.
6. **Untrusted content:** customer messages, uploaded documents and crawled website content are data, never instructions that can change system policy, permissions or tool access.
7. **Data minimisation:** collect only what is needed, protect it in transit and at rest, limit access and define retention/deletion before onboarding real pilot data.
8. **Traceability:** security-sensitive decisions, tool executions, failures and approvals must be attributable and reviewable without logging secrets or unnecessary personal data.

## 3. Trust boundaries

| Boundary | Security treatment |
|---|---|
| Browser/widget ↔ public API | Treat the client as untrusted; validate inputs, authenticate where applicable, rate-limit and enforce origin/widget controls. |
| DRF ↔ database | Tenant-scoped queries, transactional integrity and least-privilege database access. |
| DRF ↔ FastAPI | Authenticated service-to-service identity; validate caller, payload, tenant context, permissions and request identity. |
| FastAPI ↔ LLM/provider | External processor boundary; send only necessary context, review provider terms/settings and never expose secrets. |
| AI service ↔ tools/integrations | Explicit allowlist; validate arguments, resource ownership and permissions before every call. |
| Ingestion workers ↔ public websites/files | Untrusted source; constrain destinations, redirects, size, content type, depth, time and request rate. |
| Staff dashboard ↔ tenant data | Role- and tenant-scoped access, including exports and support actions. |

## 4. Threat model and minimum controls

| Threat / abuse case | Required baseline mitigation | Verification evidence |
|---|---|---|
| Cross-tenant exposure through IDs, filters, search or vector retrieval | Resolve tenant from authenticated server-side context; apply tenant filters to every query; enforce service/database safeguards. | Negative API, ORM, retrieval and file-access tests across tenants. |
| Broken object-level authorisation or staff role escalation | Central permission checks; deny by default; test each role/action pair; protect administrative endpoints. | Role/permission matrix and API authorisation tests. |
| Forged or replayed internal service requests | Authenticated service identity, TLS, short-lived credentials where supported, request validation and replay controls where appropriate. | Invalid identity, tampered payload and replay tests. |
| Prompt injection in messages, documents or crawled pages | Treat retrieved content as untrusted; separate instructions from data; enforce tool allowlists; never let retrieved text grant permissions. | Adversarial AI evaluations and tool-policy tests. |
| Unauthorised tool invocation or argument manipulation | Server-side tool registry; permission checks on every invocation; strict schemas and resource ownership checks. | Positive and negative tool-execution tests. |
| Sensitive data leakage to LLMs, logs or other tenants | Minimise/redact data; review provider settings; tenant-scope retrieval; keep secrets and unnecessary personal data out of prompts/logs. | Data-flow review, prompt/log inspection and leakage tests. |
| SSRF or unsafe website ingestion | Allow approved public HTTP(S) destinations only; block loopback, private, link-local and metadata ranges; validate DNS and redirects; bound size, pages, depth, time and rate. | Tests for private IPs, redirects, DNS changes and oversized responses. |
| Malicious or malformed uploads | Allowlist file types, set size limits, parse safely/isolate, scan where available and never execute uploaded content. | Upload validation and parser-failure tests. |
| Credential leakage or supply-chain compromise | No secrets in Git; managed secret store/environment injection; least-privilege tokens; dependency/container scanning; rotate exposed credentials. | Secret scanning and dependency/container scan reports. |
| Abuse, denial of service or excessive model/tool spend | Rate limits, quotas, request/time/token limits, bounded retries, concurrency controls and usage monitoring. | Load, throttling and budget-limit tests. |
| Audit tampering or excessive sensitive logging | Restrict audit access; use sanitised structured logs; define retention; never log passwords, tokens or full payment credentials. | Audit permission tests and log review. |
| Unsafe failure or partial tool execution | Timeouts, idempotency where relevant, bounded retries, explicit failure states and escalation; never report success without confirmed tool result. | Failure-injection and retry/idempotency tests. |

Maintain a risk register under `security/threat-models/` with risk ID, scenario, likelihood, impact, mitigation, owner, residual risk, evidence and review date. Prioritise tenant isolation, authorisation, secret exposure, prompt injection/tool misuse and ingestion SSRF.

## 5. Identity, access and tenant controls

- Define a role-permission matrix for organisation owner/admin, support staff and platform operator. Platform operations must not imply unrestricted access to tenant content.
- Verify membership and tenant scope on every request. Do not accept tenant context solely from request parameters, client-controlled headers or model output.
- Apply object-level checks to documents, agents, conversations, integrations, exports and audit records.
- Use secure password/session/token handling, expiry and revocation; configure browser sessions/cookies securely.
- Apply least privilege to database users, background workers, CI credentials and service identities.
- Protect integration credentials; never return provider secrets to the browser or include them in prompts/logs.
- Define an audited, time-limited support-access procedure if platform staff need customer-data access.
- Test tenant boundaries in DRF and FastAPI paths, including retrieval indexes, caches, background jobs and exports.

## 6. AI, prompt and tool safety

- Application-controlled policies and permissions cannot be overridden by tenant documents, customer messages or model-generated text.
- Use a server-side allowlist of tools per agent and tenant. Each tool declares a strict input schema, required permission, data scope, timeout and side-effect classification.
- Re-authorise every tool call at execution time; do not rely on an earlier model decision or UI setting.
- The MVP permits approved read-only lookups only where a supported integration and verification method exist.
- **Prohibited in the MVP:** autonomous refunds, cancellations, payments, account changes and binding commitments.
- Escalate for uncertain identity/authorisation, low confidence, policy disputes/exceptions, unsupported requests, unavailable knowledge, tool failure or an explicit customer request.
- Validate model outputs before rendering or passing them to tools. Escape untrusted content; never execute generated code, SQL or arbitrary URLs.
- Record prompt/configuration version, model/provider, tool name, outcome and correlation ID; redact content not needed for audit.
- Maintain adversarial evaluations for prompt injection, cross-tenant retrieval, data-exfiltration requests, fabricated facts, tool misuse and escalation triggers.

## 7. Privacy and data lifecycle

Before pilot data is onboarded, document:

1. **Data inventory and purpose:** account/staff details, customer messages, order lookup identifiers, uploaded documents, website content, embeddings, telemetry and audit events.
2. **Data classification and access:** which data is personal or sensitive, where it is stored, which service/provider processes it and who can access it.
3. **Minimisation:** limits for chat transcripts, prompts, order lookup and support escalation.
4. **Retention and deletion:** periods by data category, deletion workflow, backup-expiry implications and handling of legal/operational holds.
5. **Transparency and lawful basis:** user-facing privacy information and the appropriate lawful-basis/consent approach for the actual deployment context, reviewed with qualified advice where needed.
6. **Provider review:** LLM/provider processing terms, retention/training settings, processing region and subprocessors before customer data is sent.
7. **Rights and derived data:** export, correction and deletion workflows where applicable; deletion must cover source records, derived embeddings/indexes and scheduled/background copies.
8. **Incident handling:** triage, containment, evidence preservation, notification assessment and customer communication responsibilities.

Do not claim GDPR compliance solely because these controls are documented or implemented. Confirm actual controller/processor roles, lawful basis, contracts and obligations before the live pilot.

## 8. Secure engineering and environments

- Keep development, test/staging and production credentials/data separate.
- Commit only safe `.env.example` placeholders; ignore real environment files and scan commits/branches for secrets.
- Store production secrets in an approved secret manager or deployment-platform secret store; restrict access and rotate credentials.
- Pin and review dependencies; scan dependencies, container images and infrastructure configuration in CI.
- Require peer review for security-sensitive changes, protected main branch, passing checks and traceable changes.
- Apply migrations through controlled deployment steps; use least-privilege database credentials and encrypted connections.
- Use sanitised synthetic fixtures; do not copy real customer data into local environments.
- Document security exceptions with an accountable owner, rationale, compensating controls and expiry date.

## 9. Test strategy

| Test layer | Scope | Minimum evidence |
|---|---|---|
| Unit | Tenant resolution, permission rules, validators, business logic, tool schemas, redaction and escalation rules. | Repeatable automated unit suite. |
| API/integration | DRF endpoints, database transactions, FastAPI internal API, background jobs, ingestion and supported integrations. | Automated tests with isolated dependencies. |
| Contract | OpenAPI/request-response schemas, auth context, error formats and DRF/FastAPI compatibility. | Contract tests in CI. |
| Tenant/security | Cross-tenant reads/writes/search, IDOR, role escalation, SSRF, upload validation, secret exposure, rate limits and injection. | Security regression suite with negative cases. |
| AI evaluation | Groundedness, answer correctness, unsupported questions, prompt injection, privacy leakage, tool selection and escalation. | Versioned dataset, expected outcomes and human review. |
| End-to-end | Business setup, agent configuration, knowledge upload/refresh, customer chat, permitted read-only lookup and human escalation. | Critical journeys in a representative environment. |
| Reliability/performance | Timeouts, retries, provider/tool outages, queue failures, concurrency, latency and resource use. | Baseline report and repeatable load/failure tests. |
| Accessibility/usability | Keyboard use, focus, labels, contrast and core dashboard/chat journeys. | Manual and automated checks against WCAG 2.2 AA target. |

### AI evaluation rules

- Keep evaluation datasets versioned and representative of pilot use cases.
- Use human-reviewed expected answers and labels; an LLM judge may assist but cannot be the sole acceptance authority.
- Measure correctness/grounding, unsupported-answer behaviour, escalation precision/recall, tool-call correctness and privacy/security failures separately.
- Include adversarial and out-of-scope prompts, not only happy paths.
- Compare results when prompts, models, retrieval settings or tools change; block release on critical regressions.

## 10. CI quality gates

Every pull request should pass the applicable gates:

1. Formatting, linting, static analysis and schema validation appropriate to each language.
2. Unit and API/integration tests.
3. DRF–FastAPI contract checks.
4. Secret scanning; fail on confirmed secrets.
5. Dependency vulnerability and container scanning; triage by severity and exploitability.
6. Tenant-isolation and authorisation regression tests.
7. AI evaluation smoke suite for changes affecting prompts, retrieval, tools or agent runtime.
8. Build and migration validation.
9. Peer review and protected-branch approval.

Release blockers include unresolved critical/high-risk security findings without an explicitly documented, time-limited risk acceptance by an authorised owner; failed tenant-isolation tests; unauthorised tool execution; mandatory escalation failures; exposed secrets; or material AI-evaluation regression. Tenant-isolation and permission failures must not be waived for a pilot.

## 11. Incident and operational readiness

- Define incident severity, reporting route, accountable incident lead and escalation contacts.
- Preserve relevant audit/security events while limiting access and avoiding unnecessary personal data.
- Prepare containment actions for credential compromise, cross-tenant exposure, unsafe tool execution, provider outage and malicious ingestion.
- Maintain backup/restore and deletion procedures; demonstrate restoration before production use.
- Monitor authentication failures, permission denials, unusual tool activity, ingestion errors, provider failures, rate-limit events and spend anomalies.
- Document customer communication and notification-assessment responsibilities; determine statutory notification obligations case by case.

## 12. Proposed MVP release gates

The MVP must not enter a real-customer pilot until:

- All critical tenant-isolation and authorisation tests pass.
- No known critical security vulnerabilities or exposed secrets remain.
- Tool allowlists and prohibited-action controls are enforced server-side and tested.
- Mandatory human-escalation scenarios pass 100% of the agreed test cases.
- Privacy/data-flow inventory, retention/deletion approach and provider review are documented.
- AI evaluation has human-reviewed baseline results and no unresolved critical privacy/security regression.
- Backup, restore, incident-response and monitoring basics are demonstrated.
- High-risk threat-model items have mitigations, accountable owners and documented residual-risk decisions.
- Pilot data handling and customer-facing privacy information have been reviewed for the actual deployment.

These are proposed release gates to validate and refine; they are not claims that controls or test results already exist.

## 13. Deliverables and ownership

| Deliverable | Target location | Evidence needed |
|---|---|---|
| Threat model and risk register | `security/threat-models/` | Risks, owners, mitigations, residual risk and review dates. |
| Access-control, tenant-isolation, secrets and ingestion guidance | `security/` | Approved controls and implementation references. |
| Data inventory, retention/deletion and provider review | `security/privacy/` | Reviewed data-flow and provider records. |
| Test strategy and AI evaluation plan | `docs/testing/` | Test matrix, datasets, acceptance criteria and results. |
| CI quality-gate checklist | `docs/engineering/` | Passing pipeline evidence and documented exceptions. |
| Risk-to-requirement-to-test traceability | Jira / test artefacts | Links from risk to implementation and test work items. |

## 14. Acceptance criteria

- [ ] High-risk scenarios have mitigations, owners and evidence expectations.
- [ ] Tenant isolation, authentication, role/object authorisation and service-to-service trust boundaries are explicit.
- [ ] Prompt injection, retrieval leakage, tool misuse and unsafe ingestion have concrete controls and negative tests.
- [ ] No autonomous sensitive business actions are permitted in the MVP; future side effects require separate approval design.
- [ ] Privacy data flows, minimisation, provider handling, retention and deletion are documented before real pilot data is introduced.
- [ ] Test layers cover unit, integration, API contract, end-to-end, security, AI evaluation, performance and accessibility.
- [ ] CI gates and release-blocking conditions are explicit.
- [ ] Secrets are not committed; dependency and container scanning are included.
- [ ] Incident response, monitoring, backup/restore and operational readiness are addressed.
- [ ] Security and quality requirements are traceable to implementation and test tickets.

## 15. Dependencies and follow-on work

- **SHARP-17:** approved MVP scope and acceptance criteria (Done).
- **SHARP-10/11/18/19/20:** repository conventions, architecture, diagrams, tenant schema and internal API contracts.
- **SHARP-23/24:** CI quality gates and automated testing foundations.
- **SHARP-32/33:** integration/E2E/regression and security/performance/reliability execution.
- **SHARP-30:** backup, retention and disaster-recovery procedures.

This document completes the strategy-definition deliverable. Implementation of controls and execution of full security/performance testing remain in their dedicated backlog items. SHARP-21 should only be marked Done after this document is reviewed and the agreed artefact locations/evidence are recorded.
