# SharpPace — API Boundaries and Service Contracts

**File:** `docs/engineering/architecture/api-boundaries.md`  
**Version:** 1.0  
**Status:** Draft — pending project-owner approval  
**Product:** SharpPace AI Business Operations Agent Platform  
**Scope:** MVP — e-commerce customer support and enquiry handling

---

## 1. Purpose

This document defines the technical boundaries between the services that make up SharpPace.

It establishes:

- Which service owns each responsibility and business operation.
- Which service is allowed to communicate with another.
- Which data may cross each service boundary.
- How authentication, tenant context and permissions are enforced.
- How synchronous APIs and asynchronous jobs behave.
- How errors, retries, timeouts and audit events are handled.
- Which service is authoritative for each category of data.

This document is an architectural contract. Backend implementation and frontend integration must follow it.

**Core principle: A service may request an operation from another service, but it must not bypass that service's ownership or authority.**

## 2. System architecture

SharpPace uses a service-oriented architecture with Django as the authoritative SaaS application backend and FastAPI as the AI execution service.

```mermaid
flowchart TD
    C[Customer] --> W[Website Chat Widget]
    U[Business User] --> F[React Dashboard]

    W --> D[Django REST Framework]
    F --> D

    D --> A[FastAPI AI Runtime]
    A --> D

    D --> DB[(PostgreSQL)]
    D --> R[Redis]
    R --> Q[Celery Workers]
    Q --> DB

    A --> L[LLM Provider]
    A --> K[Knowledge Retrieval]
    A --> T[Authorised Tools]

    T --> D
    K --> DB
```

### 2.1 Communication rules

| Source | Destination | Communication | Purpose |
|---|---|---|---|
| React dashboard | Django REST API | HTTPS | Business application operations |
| Website chat widget | Django REST API | HTTPS / SSE | Customer conversations |
| Django | FastAPI | Authenticated internal HTTP | AI execution requests |
| FastAPI | Django | Authenticated internal HTTP | Authorised business operations |
| Django | PostgreSQL | Database connection | Core application data |
| Django | Redis | Redis protocol | Cache and job coordination |
| Celery workers | PostgreSQL | Database connection | Authorised background processing |
| FastAPI | LLM provider | Provider API | Model inference |
| FastAPI | External integrations | Controlled HTTP | Approved tool execution |

FastAPI must not connect directly to Django's application database.

The frontend must never communicate directly with FastAPI.

The LLM must never receive unrestricted access to the database or internal application APIs.

## 3. Service ownership

Service ownership is the most important rule in this architecture.

### 3.1 Django — system of record

Django and Django REST Framework own the core SaaS application.

Django is responsible for:

- User authentication and sessions.
- Organisation and tenant management.
- Memberships and invitations.
- Roles and permissions.
- Agent configuration and lifecycle.
- Knowledge-source metadata.
- Conversation and message records.
- Business integration configuration.
- Tool authorisation.
- Human escalation records.
- Audit events.
- Application-level analytics.
- Background job creation and tracking.

Django is the authority for business identity, tenant identity and access control.

### 3.2 FastAPI — AI execution service

FastAPI owns the AI execution interface and runtime.

It is responsible for:

- Accepting authenticated internal execution requests.
- Validating execution context.
- Running LangGraph workflows.
- Managing LLM interactions.
- Orchestrating retrieval.
- Selecting permitted tools.
- Validating tool inputs and results.
- Producing structured execution outcomes.
- Handling execution-level failures.
- Returning responses and execution metadata.

FastAPI does not own:

- User accounts.
- Organisation memberships.
- Roles and permissions.
- Agent configuration as the authoritative business record.
- Conversation history as the authoritative business record.
- Business integration credentials.
- Tenant membership decisions.

FastAPI may maintain temporary execution state, but it must not become a competing source of truth for application records.

### 3.3 Frontend — presentation and interaction

React owns the presentation layer.

It is responsible for:

- Dashboard screens.
- User interaction.
- Form validation for usability.
- Displaying server-provided capabilities.
- Conversation presentation.
- Chat widget presentation.
- Loading, empty and error states.

The frontend is not an authority for:

- Authentication decisions.
- Tenant isolation.
- Permission enforcement.
- Tool access.
- Agent execution authorisation.
- Sensitive business operations.

Frontend permission checks are for user experience only. Every protected operation must be checked again by Django.

### 3.4 Celery workers — background processing

Celery workers execute background jobs initiated through authorised application workflows.

Examples include:

- Document ingestion.
- Website refresh.
- Document processing and embedding generation.
- Long-running maintenance tasks.
- Other explicitly approved asynchronous workflows.

Workers must not invent their own tenant context or bypass application-level permission and ownership rules.

### 3.5 Ownership matrix

| Capability | Authoritative owner |
|---|---|
| Users and authentication | Django |
| Organisations and tenants | Django |
| Memberships and RBAC | Django |
| Agent configuration | Django |
| Conversation records | Django |
| Message records | Django |
| Knowledge-source metadata | Django |
| Original document storage metadata | Django |
| Document processing workflow | Celery / authorised ingestion service |
| AI execution workflow | FastAPI |
| LLM interaction | FastAPI |
| Tool authorisation | Django |
| Tool orchestration | FastAPI |
| Human escalation records | Django |
| Audit records | Django |
| UI state | React |

## 4. Public API boundary: Frontend ↔ Django

All browser-facing application requests must pass through Django REST Framework.

### 4.1 Base path

Proposed API base path:

`/api/v1/`

All public application endpoints must use the versioned API namespace.

### 4.2 Public endpoint conventions

The following are proposed MVP endpoint contracts. They define the intended interface, not implemented endpoints.

| Resource | Method | Proposed endpoint | Purpose |
|---|---|---|---|
| Authentication | POST | `/api/v1/auth/login/` | Authenticate user |
| Authentication | POST | `/api/v1/auth/logout/` | End session |
| Authentication | GET | `/api/v1/auth/me/` | Current user and capabilities |
| Organisations | GET | `/api/v1/organisations/` | List accessible organisations |
| Organisations | GET | `/api/v1/organisations/{id}/` | Retrieve organisation |
| Members | GET | `/api/v1/members/` | List organisation members |
| Members | POST | `/api/v1/members/invitations/` | Invite a member |
| Agents | GET | `/api/v1/agents/` | List agents |
| Agents | POST | `/api/v1/agents/` | Create an agent |
| Agents | GET | `/api/v1/agents/{id}/` | Retrieve agent |
| Agents | PATCH | `/api/v1/agents/{id}/` | Update agent |
| Agents | POST | `/api/v1/agents/{id}/activate/` | Activate agent |
| Agents | POST | `/api/v1/agents/{id}/deactivate/` | Deactivate agent |
| Knowledge | GET | `/api/v1/knowledge/sources/` | List sources |
| Knowledge | POST | `/api/v1/knowledge/sources/` | Register a source |
| Knowledge | POST | `/api/v1/knowledge/sources/{id}/refresh/` | Request refresh |
| Conversations | GET | `/api/v1/conversations/` | List conversations |
| Conversations | GET | `/api/v1/conversations/{id}/` | Retrieve conversation |
| Conversations | GET | `/api/v1/conversations/{id}/messages/` | Retrieve messages |
| Conversations | POST | `/api/v1/conversations/{id}/messages/` | Submit a message |
| Conversations | POST | `/api/v1/conversations/{id}/escalate/` | Request escalation |
| Analytics | GET | `/api/v1/analytics/overview/` | Retrieve overview metrics |

Endpoint names and resource groupings must be reviewed against the final Django application structure before implementation.

### 4.3 Public request rules

Every protected request must:

1. Authenticate the caller.
2. Resolve the active organisation from validated membership context.
3. Check the caller's membership and permissions.
4. Validate the requested resource belongs to the active tenant.
5. Validate the request body and query parameters.
6. Execute the authorised operation.
7. Return only information the caller is permitted to access.

A client-supplied `tenant_id` must never be sufficient evidence of tenant membership.

Where an organisation identifier appears in a route, Django must still verify that the authenticated user belongs to that organisation and can perform the requested action.

### 4.4 Example public request

```http
POST /api/v1/agents/
Authorization: Bearer <access_token>
Content-Type: application/json
```

```json
{
  "name": "Online Store Support",
  "description": "Handles common customer enquiries",
  "configuration_mode": "guided"
}
```

The backend derives the tenant and user from the authenticated request context.

It must not trust a tenant identifier supplied in the request body.

## 5. Internal API boundary: Django ↔ FastAPI

This is the most sensitive service boundary in the MVP.

Django decides whether an operation is authorised. FastAPI executes the approved AI workflow.

### 5.1 Internal API namespace

Proposed internal API base path:

`/internal/v1/`

These endpoints must not be exposed as public browser-facing endpoints.

### 5.2 Initial internal endpoints

| Method | Proposed endpoint | Purpose |
|---|---|---|
| POST | `/internal/v1/agent-runs/` | Start an agent execution |
| GET | `/internal/v1/agent-runs/{run_id}/` | Retrieve execution status |
| POST | `/internal/v1/agent-runs/{run_id}/cancel/` | Request cancellation |
| GET | `/internal/v1/health/` | Internal service health |

The exact execution lifecycle and whether the initial MVP requires a separate status endpoint will be confirmed during implementation design.

### 5.3 Execution request contract

Django must construct the execution request after authentication, tenant resolution and permission checks.

Proposed request:

```json
{
  "request_id": "req_example_001",
  "tenant_id": "tenant_internal_id",
  "user_id": "user_internal_id",
  "agent_id": "agent_internal_id",
  "conversation_id": "conversation_internal_id",
  "execution": {
    "message": "Where is my order?",
    "channel": "website_chat"
  },
  "capabilities": [
    "search_knowledge_base"
  ],
  "metadata": {
    "locale": "en-GB"
  }
}
```

This is a conceptual contract. Exact identifier formats, allowed fields and schema definitions must be finalised before the endpoint is implemented.

Important rules:

- Django constructs the tenant and user context.
- FastAPI validates the required fields.
- FastAPI authenticates the calling service.
- The capability list is a restricted execution context, not an independent permission grant.
- FastAPI must not allow the LLM to add capabilities.
- Message content is untrusted input.
- Sensitive information must not be added to the execution context unless necessary.

### 5.4 Execution response contract

Proposed successful response:

```json
{
  "request_id": "req_example_001",
  "run_id": "run_example_001",
  "status": "completed",
  "result": {
    "message": "I can help you check your order status."
  },
  "execution": {
    "tools_used": [],
    "escalation_required": false
  }
}
```

The response must be validated by Django before it is presented to the customer or persisted as an authoritative application record.

FastAPI must not be allowed to return arbitrary application state changes for Django to apply without validation.

### 5.5 Internal service authentication

Django-to-FastAPI communication must use service authentication.

The selected mechanism must provide:

- Authenticated service identity.
- Protected transport using TLS.
- Credential rotation.
- Secret storage outside source code.
- Request integrity.
- Explicit audience or destination validation.
- Protection against replay where required.

A static shared secret may be suitable for an early controlled development environment, but production authentication must be reviewed before deployment.

The exact production mechanism remains an architecture decision.

### 5.6 FastAPI trust rules

FastAPI must not assume that a request is safe simply because it comes from Django.

It must validate:

- Calling service identity.
- Required request fields.
- Identifier formats.
- Agent and conversation context.
- Allowed execution capabilities.
- Request size limits.
- Execution timeout.
- Request and correlation identifiers.

FastAPI must not accept direct browser requests as trusted internal execution requests.

## 6. Tenant context and RBAC propagation

Tenant isolation is a non-negotiable system requirement.

### 6.1 Tenant resolution

The trusted request flow is:

```mermaid
flowchart TD
    A[Incoming Request] --> B[Authenticate User]
    B --> C[Resolve Organisation Context]
    C --> D{Valid Membership?}
    D -->|No| E[Reject Request]
    D -->|Yes| F[Check Required Permission]
    F --> G{Authorised?}
    G -->|No| E
    G -->|Yes| H[Validate Resource Ownership]
    H --> I[Execute Operation]
```

Tenant resolution must happen server-side.

A user who belongs to multiple organisations must operate within an explicitly selected and validated active organisation.

### 6.2 Permission enforcement

Django is the authoritative permission enforcement point for business operations.

The platform must distinguish:

- Role assignment.
- Permission assignment.
- Resource ownership.
- Resource scope.
- Actual permission to perform an operation.

A role name alone must not be treated as sufficient authorisation.

### 6.3 Permission scopes

The permission model is expected to support the agreed scope categories:

- `tenant`
- `team`
- `assigned`
- `own`

Django must calculate the effective access scope for each operation.

FastAPI receives only the minimum capabilities required for an execution.

It must not receive a broad role such as `admin` and independently decide what that role can do.

### 6.4 Tool authorisation

Before a tool is executed:

1. FastAPI identifies the requested tool.
2. FastAPI verifies the tool is included in the allowed execution capabilities.
3. FastAPI validates the tool input.
4. The operation is routed through an authorised backend service.
5. Django verifies the actual user, tenant, resource and permission.
6. The authorised operation is executed.
7. The result is returned with an execution reference.
8. The outcome is recorded for audit.

An LLM decision is never an authorisation decision.

### 6.5 Tenant isolation requirements

Every tenant-owned resource must be protected against cross-tenant access.

This applies to:

- Agents.
- Knowledge sources.
- Documents and document chunks.
- Conversations.
- Messages.
- Execution records.
- Integration records.
- Audit information.
- Analytics.

Tenant isolation must be enforced at the application and data-access layers.

Tests must include attempts to access resources using identifiers belonging to another tenant.

## 7. FastAPI ↔ Django tool boundary

FastAPI must not directly write to Django-owned business tables.

For example, the AI runtime may decide that a support ticket should be created, but it must request the operation through Django.

### 7.1 Proposed internal business-operation endpoints

| Method | Proposed endpoint | Purpose |
|---|---|---|
| POST | `/internal/v1/tools/knowledge-search/` | Search approved tenant knowledge |
| POST | `/internal/v1/tools/order-status/` | Retrieve authorised order status |
| POST | `/internal/v1/tools/product-information/` | Retrieve product information |
| POST | `/internal/v1/tools/support-tickets/` | Create an approved support ticket |
| POST | `/internal/v1/tools/escalations/` | Create a human escalation |

These endpoints are proposed interfaces. Each tool must only be introduced when its underlying business capability and pilot integration are approved.

### 7.2 Tool request context

Each tool request must carry sufficient context to validate the operation:

- Request ID.
- Tenant ID.
- User or execution principal.
- Agent ID.
- Conversation ID where relevant.
- Tool name.
- Validated input.
- Correlation ID.

The receiving service must independently verify the relevant identifiers and resource ownership.

### 7.3 Read-only and state-changing operations

The initial MVP prioritises read-only operations.

| Operation | MVP policy |
|---|---|
| Search knowledge | Allowed with tenant validation |
| Read product information | Allowed where a supported source exists |
| Read order status | Allowed where customer verification and integration are supported |
| Classify enquiry | Allowed |
| Create support ticket | Allowed only through an approved workflow |
| Escalate to human | Allowed |
| Issue refund | Not permitted autonomously |
| Cancel order | Not permitted autonomously |
| Process payment | Not permitted |
| Change customer account details | Not permitted autonomously |

Future state-changing operations require a separate approval workflow, explicit permissions, audit records and human confirmation.

## 8. Database and data ownership boundaries

### 8.1 PostgreSQL

PostgreSQL is the authoritative relational data store for the core application.

Django owns the application data model and its business transactions.

FastAPI must not create a parallel application data model by directly writing into Django-owned tables.

### 8.2 pgvector

pgvector may be used for knowledge retrieval.

The logical ownership of knowledge sources, document status, tenant association and processing lifecycle remains with Django.

Retrieval must always be tenant-scoped.

No vector search may return information belonging to a different tenant.

### 8.3 Redis

Redis is used for supporting runtime infrastructure, such as:

- Cache entries.
- Celery coordination.
- Temporary execution coordination.
- Rate-limiting state where appropriate.

Redis must not become the authoritative store for permanent business records.

### 8.4 File and document storage

Original documents and processed artifacts must use controlled storage.

The document metadata, tenant association, ownership and processing status must be maintained through the application.

Storage access must be scoped and must not rely on obscurity of file URLs.

### 8.5 Data ownership rule

A service may cache or temporarily process data owned by another service, but it must not silently become the authoritative owner of that data.

## 9. Asynchronous processing boundary

Long-running work must not block normal application requests unnecessarily.

### 9.1 Initial asynchronous use cases

- Document ingestion.
- Website refresh.
- Text extraction.
- Chunking and embedding generation.
- Long-running processing jobs.
- Other approved background tasks.

### 9.2 Job lifecycle

```mermaid
flowchart TD
    A[User Requests Operation] --> B[Django Validates Request]
    B --> C[Create Job Record]
    C --> D[Publish Job]
    D --> E[Celery Worker]
    E --> F[Process Job]
    F --> G{Successful?}
    G -->|Yes| H[Mark Completed]
    G -->|No| I[Record Failure]
    H --> J[Update Job Status]
    I --> J
    J --> K[Frontend Retrieves Status]
```

### 9.3 Job contract

Each background job must include:

- Job identifier.
- Tenant identifier.
- Job type.
- Resource identifier.
- Creation timestamp.
- Correlation identifier.
- Required processing parameters.

The worker must validate the job and resource ownership before processing.

### 9.4 Job status

The application should expose a consistent lifecycle, initially:

- `queued`
- `running`
- `completed`
- `failed`
- `cancelled`

Retries must be controlled and must not create duplicate business records.

The job record must preserve enough information to investigate failures.

### 9.5 Idempotency

Where a job or API operation may be retried, it must use an appropriate idempotency strategy.

A repeated request must not accidentally:

- Create duplicate tickets.
- Duplicate ingestion records.
- Duplicate conversation messages.
- Execute the same sensitive operation more than once.

## 10. Response and error contracts

All public and internal APIs should use predictable response structures.

### 10.1 Successful response

Proposed public response:

```json
{
  "success": true,
  "data": {
    "id": "resource_id"
  },
  "meta": {
    "request_id": "req_example_001"
  }
}
```

### 10.2 Error response

Proposed error structure:

```json
{
  "success": false,
  "error": {
    "code": "PERMISSION_DENIED",
    "message": "You do not have permission to perform this action.",
    "details": {}
  },
  "meta": {
    "request_id": "req_example_001"
  }
}
```

Error messages must not expose internal implementation details, secrets, stack traces or information about resources the caller is not authorised to access.

### 10.3 HTTP status conventions

| Status | Meaning |
|---|---|
| 200 | Successful request |
| 201 | Resource created |
| 202 | Accepted for asynchronous processing |
| 204 | Successful operation with no response body |
| 400 | Invalid request |
| 401 | Authentication required or invalid |
| 403 | Authenticated caller lacks permission |
| 404 | Resource not found or not accessible under the chosen disclosure policy |
| 409 | Resource or operation conflict |
| 413 | Request too large |
| 422 | Valid request structure but unacceptable data or operation |
| 429 | Rate limit exceeded |
| 500 | Unexpected application error |
| 502 | Upstream service failure |
| 503 | Service temporarily unavailable |
| 504 | Upstream timeout |

The final error mapping must be consistent across DRF and FastAPI.

### 10.4 Error ownership

Django owns public API error translation.

FastAPI owns AI runtime and execution errors.

Django must not expose raw FastAPI exceptions to the browser.

The public API should return stable error codes that the frontend can handle.

## 11. Timeouts, retries and circuit protection

Each service call must have an explicit timeout.

The implementation must distinguish:

- Client request timeout.
- Django-to-FastAPI timeout.
- LLM provider timeout.
- External integration timeout.
- Background job execution timeout.

Retries must only occur where safe.

Non-idempotent operations must not be retried blindly.

Repeated upstream failures should be handled using appropriate circuit protection or temporary service unavailability responses.

The exact timeout values and retry limits must be established through implementation testing and pilot performance measurements.

## 12. Streaming response boundary

The website chat experience may use Server-Sent Events (SSE) for streamed responses.

The browser connects to Django, not directly to FastAPI.

Django remains responsible for:

- Authenticating the customer session or chat token.
- Validating the conversation.
- Resolving the tenant and agent.
- Applying rate limits.
- Creating the conversation message.
- Authorising the execution.
- Managing the customer-facing stream.
- Persisting the final result.

FastAPI may stream execution events internally, but the public stream must remain controlled by Django.

### 12.1 Proposed event types

| Event | Purpose |
|---|---|
| `message_started` | Execution has started |
| `message_delta` | A response fragment is available |
| `tool_started` | An authorised tool has started |
| `tool_completed` | Tool execution completed |
| `escalation_required` | Human intervention is required |
| `message_completed` | Response completed |
| `message_error` | Execution failed |

Internal reasoning, hidden prompts, provider credentials and private chain-of-thought must never be sent to the customer.

Only approved user-facing response content and safe operational status events may be streamed.

### 12.2 Stream completion

A response must not be marked as successfully completed merely because the connection closed.

The application must distinguish successful completion, interruption, timeout, cancellation and execution failure.

## 13. External LLM and integration boundaries

### 13.1 LLM providers

FastAPI is responsible for communication with LLM providers.

Django should not need to know provider-specific prompt formats or model APIs.

FastAPI must:

- Use approved provider configurations.
- Protect API credentials.
- Apply timeouts and error handling.
- Minimise data sent to external providers.
- Avoid logging sensitive prompt content unnecessarily.
- Validate provider responses.
- Handle provider unavailability safely.

The selected provider and production model configuration remain open decisions.

### 13.2 External business integrations

External integrations must be accessed through controlled integration interfaces.

Integration credentials must be stored securely and must never be exposed to the browser or LLM.

Where an integration accesses customer or order data, the operation must validate the appropriate customer context and tenant configuration.

### 13.3 Website ingestion security

Website ingestion must:

- Restrict access to authorised public domains.
- Validate URLs and redirects.
- Block private, loopback and internal network destinations.
- Apply request, page, depth and time limits.
- Reject unsupported schemes.
- Record source URLs.
- Treat retrieved content as untrusted.
- Avoid executing scripts or arbitrary retrieved instructions.

Website content must never be allowed to grant additional agent permissions.

## 14. Audit and observability boundary

Every important business and AI operation must be traceable.

### 14.1 Correlation identifiers

A request should have a correlation identifier that follows it through:

```text
Frontend
   |
   v
Django request
   |
   v
FastAPI execution
   |
   v
LLM / Tool execution
   |
   v
Django persistence
```

The identifier should be included in relevant structured logs and error responses.

### 14.2 Audit events

The application should record relevant events such as:

- Authentication and access changes.
- Organisation and membership changes.
- Role and permission changes.
- Agent configuration changes.
- Agent activation and deactivation.
- Knowledge ingestion.
- Tool execution.
- Human escalation.
- Sensitive operation approval or rejection.
- Administrative actions.

Audit records must be tenant-aware and protected against unauthorised modification.

### 14.3 Logging restrictions

Do not log:

- Passwords.
- Authentication tokens.
- API secrets.
- Full payment credentials.
- Unnecessary personal information.
- Sensitive internal prompts.
- Unredacted private documents by default.

Logs should prioritise structured metadata, identifiers, status codes, durations and safe error summaries.

## 15. API versioning and compatibility

Public and internal APIs must be versioned.

Initial convention:

- Public: `/api/v1/`
- Internal: `/internal/v1/`

A breaking contract change requires a deliberate versioning decision.

Non-breaking additions should be designed so existing clients can continue to operate.

The frontend must not depend on undocumented internal FastAPI endpoints.

The Django-to-FastAPI contract must be documented and tested independently of frontend implementation.

Any contract change must include:

1. Updated contract documentation.
2. Updated schema validation.
3. Updated automated tests.
4. Compatibility review.
5. Approval where the change affects an established boundary.

## 16. Security requirements at every boundary

| Boundary | Required controls |
|---|---|
| Browser → Django | Authentication, CSRF protection where applicable, input validation, rate limiting |
| Chat widget → Django | Secure chat session, origin controls, abuse protection, rate limiting |
| Django → FastAPI | Service authentication, TLS, request validation, timeout |
| FastAPI → Django | Service authentication, operation-specific authorisation, request validation |
| FastAPI → LLM | Secret protection, data minimisation, output validation |
| FastAPI → external tools | Allowlist, schema validation, scoped credentials |
| Django → PostgreSQL | Controlled access, tenant-aware queries, transactions |
| Workers → data stores | Job validation, tenant context, least privilege |
| Website ingestion → internet | URL validation, redirect controls, SSRF prevention |

Security checks must be enforced on the server side.

No frontend control, LLM instruction, agent configuration or tool description may override server-side authorisation.

## 17. Test requirements

The API boundaries are not considered implemented until the relevant contracts are covered by automated tests.

### 17.1 Django API tests

- Unauthenticated access is rejected.
- Authenticated users can access only authorised organisations.
- Users cannot retrieve another tenant's resources.
- Users cannot modify resources outside their permissions.
- Invalid request payloads are rejected.
- Invalid resource identifiers are handled safely.
- Public error responses follow the agreed structure.
- API responses do not expose internal secrets or sensitive fields.

### 17.2 Internal service tests

- Unauthenticated internal requests are rejected.
- Invalid service credentials are rejected.
- Malformed execution requests are rejected.
- Missing tenant context is rejected.
- Invalid agent/conversation relationships are rejected.
- Unsupported capabilities are rejected.
- FastAPI does not accept browser requests as trusted service requests.
- Django validates FastAPI responses before persistence.

### 17.3 RBAC and tenant isolation tests

- Tenant A cannot access Tenant B's agents.
- Tenant A cannot retrieve Tenant B's conversations.
- Tenant A cannot retrieve Tenant B's knowledge.
- Tenant A cannot execute Tenant B's tools.
- A user without the required permission cannot perform a protected action.
- Team, assigned and own scopes are enforced.
- Removing a membership prevents further access.
- The last active organisation owner cannot be accidentally removed.

### 17.4 AI and tool tests

- The LLM cannot introduce an unapproved tool.
- Invalid tool arguments are rejected.
- Tool execution respects tenant boundaries.
- Failed tools do not produce fabricated success messages.
- Unsupported state-changing actions are rejected.
- Mandatory escalation cases reach the escalation workflow.
- Retrieved content cannot override tool permissions.

### 17.5 Async and reliability tests

- Failed jobs record their failure status.
- Retried jobs do not create duplicate records.
- Tenant context is preserved during processing.
- Job status is visible through the application API.
- Timeouts are handled safely.
- Correlation IDs are preserved across service calls.

Tests must be written before implementation under the project's agreed TDD process.

Tests must not be weakened or deleted simply to make an implementation pass.

## 18. Proposed repository documentation structure

The architecture documentation should be organised as follows:

```text
docs/
├── product/
│   └── PRD.md
│
├── architecture/
│   ├── api-boundaries.md
│   ├── system-architecture.md
│   ├── service-responsibilities.md
│   └── deployment-architecture.md
│
├── database/
│   ├── erd.md
│   └── data-ownership.md
│
├── security/
│   ├── authentication-and-rbac.md
│   ├── tenant-isolation.md
│   └── security-controls.md
│
└── engineering/
    ├── implementation-roadmap.md
    ├── testing-strategy.md
    └── development-conventions.md
```

This is the proposed documentation structure. It does not imply that all these files have already been created.

## 19. Open architecture decisions

The following decisions must be confirmed before the relevant implementation begins.

| ID | Decision | Proposed direction | Status |
|---|---|---|---|
| API-01 | Internal service authentication | Strong service-to-service authentication with TLS | Open |
| API-02 | Public authentication mechanism | Secure token/session strategy appropriate for browser clients | Open |
| API-03 | Customer chat identity | Scoped chat session/token, separate from business-user access | Open |
| API-04 | Streaming protocol | SSE for customer-facing chat | Preferred |
| API-05 | Internal execution protocol | HTTP initially; streaming requirements to be tested | Open |
| API-06 | First e-commerce integration | Select based on pilot customer discovery | Open |
| API-07 | Vector retrieval implementation | PostgreSQL with pgvector where appropriate | Preferred |
| API-08 | File storage provider | Controlled object storage | Open |
| API-09 | Exact retry and timeout policies | Establish through testing | Open |
| API-10 | API schema tooling | OpenAPI-compatible contract documentation | Proposed |

No open decision should be silently treated as approved.

## 20. Implementation gates

The API boundary document must be approved before implementation of the affected service interfaces.

The implementation sequence should be:

1. Approve this document.
2. Review the service ownership matrix.
3. Confirm internal authentication and public authentication decisions.
4. Confirm tenant context and RBAC propagation.
5. Finalise public and internal request/response schemas.
6. Define the error and execution lifecycle contracts.
7. Write the relevant contract and security tests first.
8. Implement the Django API according to the approved TDD workflow.
9. Implement the FastAPI interface against the approved contract.
10. Integrate the frontend against the public Django API.
11. Run integration, tenant isolation and security tests.
12. Update this document whenever an approved contract changes.

### Backend implementation control

The backend TDD workflow remains mandatory:

- The AI developer writes the tests first.
- Tests are run to establish the expected RED state.
- Proposed backend application code is presented as complete files in Markdown.
- The project owner reviews and explicitly approves the proposed code.
- The project owner copies approved backend code into the IDE.
- Tests are run again to establish the GREEN state.
- Corrections and refactoring follow the same review and approval process.

No backend application code may be written directly into the IDE without the project owner's approval.

Frontend implementation follows the separately agreed frontend permissions and must respect these API contracts.

---

## 21. Final architectural rule

**Django owns business authority. FastAPI owns AI execution. React owns presentation. Celery owns background job execution.**

No service may bypass another service's authority to perform an operation it does not own.

Tenant identity, user permissions, resource ownership and tool authorisation must be verified server-side.

These boundaries are mandatory for the MVP and form the foundation for extending SharpPace into additional business-operation agents.