# SharpPace — MVP Product Requirements Document (PRD)

**Company:** SharpPace AI Technologies\
**Product:** SharpPace — AI Business Operations Agent Platform\
**Version:** 0.4\
**Status:** Draft — ready for product-owner review\
**Initial pilot:** E-commerce and online retail SMEs\
**Product direction:** Configurable, multi-industry platform

---

## 1. Product Vision

SharpPace is a multi-tenant SaaS platform that enables small and medium-sized businesses to create, configure and operate AI agents that understand business information, respond to enquiries, use authorised tools and work alongside employees.

The long-term vision is to support specialised agents across customer support, sales, administration, finance, inventory and other business operations.

The first release will establish the reusable platform foundation through one practical use case: an AI customer-support and enquiry-handling agent.

**Product principle:** SharpPace must be more than a chatbot. It should retrieve trusted business information, perform permitted tasks, maintain operational context and escalate work when human judgement is required.

## 2. Problem Statement

SMEs frequently manage customer enquiries through websites, email, messaging platforms and existing support systems.

This creates recurring problems:

- Staff spend time answering repetitive questions.
- Customers experience delayed or inconsistent responses.
- Business information is scattered across websites, documents, FAQs and software.
- Employees repeatedly search for policies and product information.
- Complex enquiries are not always routed to the right person.
- Owners and managers have limited visibility into support performance.

SharpPace aims to reduce repetitive support work while preserving staff oversight, reliable information and control over business operations.

These problems and the willingness of businesses to pay for a solution remain hypotheses to validate through customer discovery.

## 3. Target Users and Initial Market

### 3.1 Overall market

The platform is intended for SMEs across multiple industries.

### 3.2 Initial pilot vertical

The first pilot will focus on **e-commerce and online retail SMEs**.

This provides a focused environment for validating recurring workflows such as:

- Product and store enquiries.
- Delivery and shipping questions.
- Order-status enquiries.
- Returns, exchanges and refund-policy questions.
- Product availability enquiries.
- Customer-support escalation.

E-commerce is the initial proving ground, not a permanent restriction on the platform.

### 3.3 Initial customer profile

The initial target is businesses that:

- Receive regular customer enquiries.
- Have a small customer-support or operations team.
- Answer recurring questions.
- Maintain policies and product information on websites or in documents.
- Have a business owner or manager responsible for support operations.

An initial customer profile of approximately 5–100 employees is a discovery hypothesis, not a validated market boundary.

### 3.4 User roles

| User                       | Responsibilities                                                         |
| -------------------------- | ------------------------------------------------------------------------ |
| Organisation owner         | Creates the business account, manages access and oversees the platform.  |
| Organisation administrator | Configures agents, knowledge sources, integrations and team access.      |
| Support staff              | Reviews conversations, handles escalations and monitors agent activity.  |
| Customer                   | Uses the retailer's website chat experience.                             |
| Platform administrator     | Manages platform operations under controlled administrative permissions. |

## 4. Product Scope

### 4.1 MVP capabilities

The first release will include:

1. User authentication and organisation management.
2. Multi-tenant data isolation.
3. Team membership and role-based permissions.
4. Customer-support agent creation and configuration.
5. Guided and advanced agent configuration.
6. Business knowledge and document management.
7. Retrieval-augmented generation (RAG).
8. Manual website knowledge refresh.
9. Customer conversations and conversation history.
10. An embeddable website chat widget.
11. Permission-controlled agent tools.
12. Human escalation and staff review.
13. Agent execution and audit history.
14. Basic operational analytics.

### 4.2 Explicit exclusions

The initial MVP will not include:

- Sales, finance, HR, inventory or other specialised agents.
- Multi-agent collaboration.
- A visual workflow builder.
- Autonomous refunds, cancellations or payment processing.
- Autonomous account changes or other sensitive state-changing operations.
- WhatsApp, email and social-media integrations.
- Broad CRM integrations.
- Integrations for every e-commerce platform.
- Continuous or scheduled website crawling.
- Advanced enterprise analytics and custom workflow automation.
- An agent marketplace.

These can be evaluated after the first customer-support use case is validated.

## 5. Brand Identity and UI/UX Design

### 5.1 Brand direction

The uploaded SharpPace logo is the definitive reference for brand identity and colour selection.

The visual direction is:

- Modern and futuristic.
- Neon-inspired but elegant.
- Premium and professional.
- Gradient accents with subtle drop shadows.
- Clean typography and clear information hierarchy.

Exact colour values must be sampled from the approved logo asset. Do not invent HEX values.

### 5.2 Interface principles

The application should feel like a professional enterprise SaaS platform.

- Use clean layouts and consistent spacing.
- Use neutral surfaces for the main interface.
- Apply logo-derived colours selectively to accents, active states and highlights.
- Maintain readable contrast and accessible controls.
- Avoid excessive glow, gradients or decorative effects.
- Make important operational information easy to locate.
- Provide clear loading, empty, success and error states.

### 5.3 Main application areas

- Overview dashboard.
- AI Agents.
- Conversations.
- Knowledge Base.
- Integrations.
- Analytics.
- Team Management.
- Settings.

### 5.4 Frontend requirements

The frontend must use:

- React.
- JavaScript and JSX.
- Material UI (MUI).

**TypeScript is explicitly excluded.** Do not introduce `.ts` or `.tsx` files into the agreed frontend implementation.

### 5.5 Design deliverables

- Application navigation and information architecture.
- Dashboard wireframes.
- Agent creation and configuration screens.
- Knowledge management screens.
- Conversation inbox and escalation screens.
- Analytics views.
- Responsive website chat widget.
- Reusable UI components and brand tokens derived from the approved logo.

## 6. Agent Creation and Configuration

Agent creation must support the previously selected **Option C — both guided and advanced configuration**.

### 6.1 Guided configuration

The default experience for non-technical business users.

It should guide the user through:

1. Agent name and purpose.
2. Business description.
3. Support tone and response behaviour.
4. Knowledge sources.
5. Permitted capabilities and tools.
6. Escalation rules.
7. Preview and testing.
8. Activation.

### 6.2 Advanced configuration

Provides additional control over:

- Agent instructions.
- Knowledge-source selection.
- Permitted tools.
- Response behaviour.
- Escalation conditions.
- Configuration settings exposed by the platform.

### 6.3 Shared configuration model

Both modes must use the same underlying validated agent configuration model.

Advanced configuration must never bypass:

- Tenant isolation.
- User roles and permissions.
- Tool allowlists.
- Server-side authorisation.
- Safety checks.
- Human-approval requirements.

Configuration changes must be validated and auditable.

## 7. Knowledge Base and RAG

### 7.1 Knowledge sources

The MVP should support approved business information such as:

- FAQs.
- Product information.
- Delivery and shipping policies.
- Returns and exchange policies.
- Refund policies.
- Business documents.
- Public website content.

### 7.2 Document management

Business users should be able to upload, view and manage supported documents and see their processing status.

The system should report ingestion failures rather than silently treating failed documents as available knowledge.

### 7.3 Website ingestion

The MVP will support a **manual website refresh** workflow.

A business can provide an authorised public website URL and explicitly trigger a refresh. Automatic scheduled crawling is deferred.

Website ingestion must use bounded and controlled crawling:

- Restrict crawling to authorised public domains.
- Apply page, depth, request and time limits.
- Validate redirects and prevent access to private or internal network addresses.
- Deduplicate content.
- Record source URLs and ingestion timestamps.
- Report failed or skipped pages.
- Treat retrieved website content as untrusted data.

### 7.4 Retrieval and answer grounding

The agent should retrieve relevant information from the correct tenant's approved knowledge sources before answering.

It must:

- Prefer relevant, current approved information.
- Avoid inventing policies, prices, stock levels or delivery dates.
- Communicate uncertainty when information is unavailable.
- Escalate when a reliable answer cannot be produced.

## 8. Customer Conversations

### 8.1 Website chat

The initial customer-facing channel is an embeddable website chat widget.

Customers should be able to:

- Start a conversation.
- Ask questions in natural language.
- Provide relevant reference information when requested.
- Receive responses from the configured agent.
- Request human assistance.

### 8.2 Conversation management

The platform should maintain:

- Conversation identifiers.
- Tenant and agent association.
- Message history.
- Timestamps.
- Conversation status.
- Escalation status.
- Relevant execution references.

Conversation records must remain isolated by tenant.

### 8.3 Resolution status

A conversation must not automatically count as resolved simply because the AI sent a response.

Resolution should be based on a meaningful signal, such as customer confirmation, verified completion or staff review.

## 9. AI Agent Runtime and Tool Calling

### 9.1 Runtime

The AI execution service will use FastAPI and LangGraph to orchestrate agent workflows.

The runtime is responsible for:

- Understanding the enquiry.
- Identifying intent.
- Retrieving approved business context.
- Selecting permitted tools.
- Validating tool inputs and results.
- Generating a grounded response.
- Applying escalation rules.
- Recording execution outcomes.

### 9.2 Initial commerce tools

Potential tools include:

| Tool                      | Purpose                                                                 |
| ------------------------- | ----------------------------------------------------------------------- |
| `search_knowledge_base`   | Retrieve approved business information.                                 |
| `get_order_status`        | Retrieve order information through an authorised read-only integration. |
| `get_product_information` | Retrieve product information where a supported source exists.           |
| `classify_enquiry`        | Categorise incoming enquiries.                                          |
| `create_support_ticket`   | Create a support record where supported.                                |
| `escalate_to_human`       | Route an enquiry to staff.                                              |
| `record_conversation`     | Persist conversation activity through authorised application services.  |

The exact initial external integration will be selected after pilot customer discovery.

### 9.3 Tool security

- Tools must have validated input schemas.
- Each tool must enforce tenant and user permissions.
- The LLM must not receive unrestricted database access.
- Tool execution must be logged.
- Timeouts and failures must be handled safely.
- Tool results must be checked before they are used in customer responses.

### 9.4 State-changing actions

The initial MVP is read-only wherever possible.

The agent must not autonomously issue refunds, cancel orders, collect payments, change account details or make financial commitments.

Any future state-changing action must be separately designed, permission-checked, audited and subject to explicit staff approval.

## 10. Human Escalation

The agent must escalate when:

- It cannot find reliable supporting information.
- Its confidence is insufficient for the request.
- The customer requests a human.
- A policy exception or dispute is raised.
- Identity or authorisation is uncertain.
- A request requires an action outside its permissions.
- An integration fails or returns ambiguous information.
- The conversation is sensitive or otherwise requires staff judgement.

The staff member should receive the conversation context, escalation reason and relevant execution information.

The agent must not claim that a human has taken action until the platform confirms it.

## 11. Multi-Tenancy and Security

### 11.1 Tenant isolation

Each organisation must have isolated access to its:

- Users and memberships.
- Agent configurations.
- Knowledge documents and chunks.
- Conversations and messages.
- Tool executions.
- Business records.
- Analytics and audit information.

Tenant isolation must be enforced server-side, not through frontend filtering alone.

### 11.2 Access control

The platform must implement role-based permissions for organisation administration, agent configuration and support operations.

### 11.3 AI security

- Treat customer messages and retrieved content as untrusted input.
- Protect against prompt injection in documents and website content.
- Enforce tool permissions outside the LLM.
- Do not expose secrets in prompts, logs or customer responses.
- Validate all service-to-service requests.
- Use least-privilege access for integrations.

### 11.4 Privacy and data handling

Before real customer data is onboarded, the implementation must define:

- Data minimisation.
- Retention and deletion rules.
- Secure document storage.
- Secure transmission.
- Access logging.
- Secret management.
- Handling of personal information in prompts, logs and evaluations.

## 12. Dashboard and Analytics

### 12.1 Overview metrics

The initial dashboard should report:

| Metric                   | Purpose                                                   |
| ------------------------ | --------------------------------------------------------- |
| Total enquiries          | Volume of customer enquiries.                             |
| AI-handled conversations | Conversations handled by the agent.                       |
| Human escalations        | Conversations requiring staff attention.                  |
| Average response time    | Speed of customer responses.                              |
| Resolution rate          | Conversations resolved using a defined resolution signal. |
| Agent failures           | Failed or interrupted executions.                         |

### 12.2 Conversation visibility

Support staff should be able to inspect conversation history, identify escalations and understand why an agent could not complete a request.

### 12.3 Analytics boundaries

The MVP should focus on useful operational visibility rather than advanced business intelligence.

## 13. Technical Architecture

### 13.1 Frontend

React + JavaScript JSX + MUI.

### 13.2 SaaS core backend

Django and Django REST Framework (DRF) own:

- Authentication.
- Organisations and tenants.
- Users, memberships and roles.
- Agent configuration.
- Knowledge metadata.
- Conversations and messages.
- Business records.
- Audit records.
- Platform-level management.

### 13.3 AI execution service

FastAPI owns the AI execution interface and runs:

- LangGraph workflows.
- Retrieval orchestration.
- LLM interactions.
- Tool selection and execution through authorised services.
- Escalation decisions.
- Execution lifecycle and AI evaluation instrumentation.

### 13.4 Service communication

The frontend communicates with the DRF API.

DRF authenticates the user, identifies the tenant and checks permissions before invoking the internal FastAPI service.

The internal request must carry validated context such as:

- Tenant ID.
- User ID.
- Agent ID.
- Conversation ID.
- Permitted capabilities.
- Request/correlation ID.

FastAPI must authenticate internal requests and validate the execution context. It must not trust arbitrary client-supplied tenant identifiers or permissions.

Django remains the source of truth for core business records. Services must not perform unrestricted cross-service database writes.

### 13.5 Data and supporting infrastructure

- PostgreSQL for relational data.
- pgvector for vector retrieval where appropriate.
- Redis for caching and coordination where needed.
- Celery for background processing where needed.
- Docker and Docker Compose for local development.

### 13.6 Streaming and background execution

Use a suitable streaming approach for customer-facing responses. Server-Sent Events (SSE) are the initial preferred option where appropriate.

Long-running ingestion and execution tasks should use background processing and expose clear status to the application.

## 14. Non-Functional Requirements

These are proposed initial pilot targets, not claims of achieved performance.

| Area                      | Proposed requirement                                                                                          |
| ------------------------- | ------------------------------------------------------------------------------------------------------------- |
| Tenant isolation          | All cross-tenant isolation tests must pass.                                                                   |
| Authorisation             | Protected APIs and tools must enforce server-side permissions.                                                |
| Grounded response quality | At least 95% acceptable answers on a curated, human-reviewed evaluation set.                                  |
| Tool reliability          | At least 99% successful outcomes across supported deterministic integration test cases.                       |
| Mandatory escalation      | 100% of predefined mandatory-escalation test cases must reach the staff workflow without unauthorised action. |
| Retrieval performance     | p95 knowledge retrieval under 1 second on the agreed pilot dataset and environment.                           |
| Responsiveness            | Measure end-to-end latency separately from external integration delays and establish a pilot baseline.        |
| Availability              | Report availability and error rates during the pilot; agree a production SLO after observing usage.           |
| Accessibility             | Core dashboard and chat flows target WCAG 2.2 AA.                                                             |
| Observability             | Structured logs, correlation IDs, execution traces and actionable error reporting.                            |
| Privacy                   | Minimise personal data and define retention/deletion controls before real customer onboarding.                |

Response quality must be assessed using a curated evaluation set and human review, not an LLM judging its own answers.

## 15. MVP Acceptance and Release Criteria

The MVP is ready for pilot release only when the following conditions are satisfied:

1. A business can register/sign in and establish an organisation.
2. Users and roles are enforced by server-side permissions.
3. Tenant isolation tests pass for users, agents, knowledge, conversations and execution records.
4. An organisation can configure its support agent using guided or advanced configuration.
5. Approved documents can be uploaded and processed with visible status.
6. An authorised website can be manually refreshed through bounded ingestion.
7. The agent can answer representative questions using approved knowledge.
8. The website chat widget can create and maintain conversations.
9. Read-only tools work only for authorised tenants and supported integrations.
10. Unsupported, sensitive and mandatory-escalation cases reach the staff workflow.
11. No prohibited autonomous financial or state-changing action can execute.
12. Conversation and execution history are available to authorised staff.
13. Basic operational analytics are available.
14. Core error, audit and execution events are observable.
15. The agreed security, accessibility and AI evaluation tests pass.
16. Pilot documentation, support procedures and known limitations are recorded.

### Pilot validation

The initial validation target is 3–5 online retailers.

Measure:

- Grounded answer quality.
- Enquiry resolution rate.
- Human escalation rate.
- Response time.
- Agent and tool failure rates.
- Staff time saved where it can be measured.
- Customer and business feedback.
- Willingness to continue using and pay for the product.

These are validation targets, not guaranteed outcomes.

## 16. Risks and Mitigations

| Risk                       | Mitigation                                                                     |
| -------------------------- | ------------------------------------------------------------------------------ |
| Scope becomes too broad    | Focus the first release on one support agent and one pilot vertical.           |
| Incorrect AI responses     | Ground answers in approved sources, evaluate quality and escalate uncertainty. |
| Cross-tenant data exposure | Enforce tenant context server-side and test isolation.                         |
| Unsafe tool execution      | Use allowlists, scoped permissions and human approval for sensitive actions.   |
| Integration complexity     | Select the first integration from actual pilot requirements.                   |
| Website ingestion abuse    | Restrict domains, enforce crawl limits and prevent private-network access.     |
| Prompt injection           | Treat retrieved content as untrusted and keep permissions outside the LLM.     |
| Poor customer adoption     | Conduct discovery and pilot with real businesses before expanding.             |
| Unclear product value      | Measure operational outcomes and willingness to pay.                           |

## 17. Product Decisions and Open Questions

### Confirmed decisions

| Area              | Decision                                                        |
| ----------------- | --------------------------------------------------------------- |
| Product direction | Multi-industry AI Business Operations Agent Platform.           |
| Initial MVP       | Customer-support and enquiry-handling agent.                    |
| Initial pilot     | E-commerce and online retail SMEs.                              |
| Agent creation    | Option C: guided and advanced configuration.                    |
| Frontend          | React + JavaScript JSX + MUI; no TypeScript.                    |
| SaaS core         | Django + Django REST Framework.                                 |
| AI service        | FastAPI + LangGraph.                                            |
| Data              | PostgreSQL + pgvector where appropriate.                        |
| Website ingestion | Manual, bounded refresh for MVP.                                |
| Integrations      | Read-only preference initially.                                 |
| Sensitive actions | No autonomous refunds, cancellations or financial transactions. |
| Escalation        | Human review for uncertain, sensitive or unauthorised requests. |

### Open decisions

- Which e-commerce platform should be supported first?
- What order/customer verification method will the pilot require?
- What is the minimum staff review workflow needed for the first pilot?
- Which exact response-latency and availability targets should be adopted after baseline measurement?
- What pricing and packaging will customers validate?

Current pricing ideas are hypotheses only and must not be treated as approved commercial terms.

## 18. Next Development Phase

The next work should follow the agreed Jira backlog order.

1. Complete product-owner review and approve this PRD.
2. Define the MVP security, privacy and testing strategy — SHARP-21.
3. Define the monorepo structure and engineering conventions — SHARP-10.
4. Establish repository and contribution controls.
5. Document platform architecture and service ownership boundaries — SHARP-11.
6. Produce C4 diagrams, workflows and sequence diagrams.
7. Design the tenant-aware database schema and ER diagrams.
8. Define internal DRF/FastAPI API contracts.
9. Design the agent runtime, knowledge ingestion and evaluation approach.
10. Establish development, CI, testing and deployment foundations before feature implementation.

**Implementation must not begin by assuming unresolved product or integration decisions are already settled.** The next tasks should convert the approved requirements into architecture, security controls and traceable delivery stories.

---

**Document control:** Version 0.4 consolidates the agreed e-commerce pilot, Option C agent configuration, technical stack, MVP boundaries and measurable acceptance criteria. Proposed targets remain subject to validation during discovery and pilot testing.
