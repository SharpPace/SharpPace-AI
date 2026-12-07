```mermaid
erDiagram
    USER {
        uuid id PK
        citext email UK
        varchar display_name
        varchar account_status
        timestamptz created_at
        timestamptz updated_at
    }
    TENANT {
        uuid id PK
        varchar name
        citext slug UK
        varchar lifecycle_status
        timestamptz created_at
    }
    TENANT_MEMBERSHIP {
        uuid id PK
        uuid tenant_id FK
        uuid user_id FK
        varchar status
        int authorization_version
        timestamptz joined_at
        timestamptz revoked_at
    }
    TENANT_OWNERSHIP {
        uuid id PK
        uuid tenant_id FK
        uuid membership_id FK
        varchar status
        timestamptz started_at
        timestamptz ended_at
    }
    TENANT_INVITATION {
        uuid id PK
        uuid tenant_id FK
        citext email
        uuid invited_by_membership_id FK
        varchar status
        varchar token_hash UK
        timestamptz expires_at
        timestamptz accepted_at
    }
    TENANT_GROUP {
        uuid id PK
        uuid tenant_id FK
        varchar name
        varchar status
    }
    GROUP_MEMBERSHIP {
        uuid id PK
        uuid tenant_id FK
        uuid group_id FK
        uuid membership_id FK
        timestamptz created_at
    }
    TENANT_TEAM {
        uuid id PK
        uuid tenant_id FK
        varchar name
        varchar status
    }
    TEAM_MEMBERSHIP {
        uuid id PK
        uuid tenant_id FK
        uuid team_id FK
        uuid membership_id FK
    }
    TENANT_ROLE {
        uuid id PK
        uuid tenant_id FK
        varchar name
        varchar role_key
        varchar status
        boolean is_system_template
        int version
    }
    PERMISSION_DEFINITION {
        uuid id PK
        varchar permission_key UK
        varchar resource
        varchar action
        varchar risk_level
        boolean is_delegable
        boolean is_active
    }
    ROLE_PERMISSION_GRANT {
        uuid id PK
        uuid tenant_id FK
        uuid role_id FK
        uuid permission_id FK
        varchar data_scope
    }
    MEMBERSHIP_ROLE {
        uuid id PK
        uuid tenant_id FK
        uuid membership_id FK
        uuid role_id FK
        uuid granted_by_membership_id FK
    }
    GROUP_ROLE {
        uuid id PK
        uuid tenant_id FK
        uuid group_id FK
        uuid role_id FK
        uuid granted_by_membership_id FK
    }
    AUTHORIZATION_AUDIT_EVENT {
        uuid id PK
        uuid tenant_id FK
        uuid actor_membership_id FK
        varchar actor_type
        varchar event_type
        varchar target_type
        uuid target_id
        jsonb redacted_diff
        varchar correlation_id
        timestamptz created_at
    }
    NAVIGATION_DEFINITION {
        uuid id PK
        varchar nav_key UK
        varchar route
        uuid required_permission_id FK
        int display_order
    }
    DASHBOARD_WIDGET_DEFINITION {
        uuid id PK
        varchar widget_key UK
        uuid required_permission_id FK
        boolean is_active
    }
    TENANT_DASHBOARD {
        uuid id PK
        uuid tenant_id FK
        varchar dashboard_key
        boolean is_default
    }
    TENANT_DASHBOARD_WIDGET {
        uuid id PK
        uuid tenant_id FK
        uuid dashboard_id FK
        uuid widget_definition_id FK
        jsonb configuration
        int display_order
    }
    CUSTOMER {
        uuid id PK
        uuid tenant_id FK
        varchar external_ref
        varchar display_name
        citext email
        timestamptz created_at
    }
    CHANNEL_CONNECTION {
        uuid id PK
        uuid tenant_id FK
        varchar channel_type
        varchar status
        varchar external_account_ref
        uuid credential_secret_ref
    }
    INTEGRATION_CONNECTION {
        uuid id PK
        uuid tenant_id FK
        varchar provider
        varchar status
        uuid credential_secret_ref
        timestamptz last_verified_at
    }
    AGENT {
        uuid id PK
        uuid tenant_id FK
        varchar name
        varchar status
        uuid active_version_id FK
        timestamptz created_at
    }
    AGENT_VERSION {
        uuid id PK
        uuid tenant_id FK
        uuid agent_id FK
        int version_number
        jsonb configuration
        varchar publication_status
        timestamptz published_at
    }
    TOOL_DEFINITION {
        uuid id PK
        varchar tool_key UK
        varchar risk_level
        boolean requires_approval
        boolean is_active
    }
    AGENT_TOOL {
        uuid id PK
        uuid tenant_id FK
        uuid agent_version_id FK
        uuid tool_definition_id FK
        jsonb configuration
        boolean enabled
    }
    KNOWLEDGE_SOURCE {
        uuid id PK
        uuid tenant_id FK
        uuid agent_id FK
        varchar source_type
        varchar source_uri
        varchar status
        timestamptz last_synced_at
    }
    KNOWLEDGE_INGESTION_JOB {
        uuid id PK
        uuid tenant_id FK
        uuid source_id FK
        varchar status
        varchar error_code
        timestamptz started_at
        timestamptz completed_at
    }
    KNOWLEDGE_DOCUMENT {
        uuid id PK
        uuid tenant_id FK
        uuid source_id FK
        varchar canonical_uri
        varchar content_hash
        varchar title
        varchar processing_status
    }
    KNOWLEDGE_CHUNK {
        uuid id PK
        uuid tenant_id FK
        uuid document_id FK
        int chunk_index
        text content
        varchar embedding_model
        int embedding_dimensions
    }
    CONVERSATION {
        uuid id PK
        uuid tenant_id FK
        uuid agent_id FK
        uuid customer_id FK
        uuid channel_connection_id FK
        uuid assigned_membership_id FK
        uuid assigned_team_id FK
        varchar status
        timestamptz started_at
        timestamptz closed_at
    }
    MESSAGE {
        uuid id PK
        uuid tenant_id FK
        uuid conversation_id FK
        varchar sender_type
        uuid sender_membership_id FK
        text content
        jsonb metadata
        timestamptz created_at
    }
    HUMAN_ESCALATION {
        uuid id PK
        uuid tenant_id FK
        uuid conversation_id FK
        uuid assigned_membership_id FK
        varchar reason
        varchar status
        timestamptz created_at
        timestamptz resolved_at
    }
    AGENT_RUN {
        uuid id PK
        uuid tenant_id FK
        uuid conversation_id FK
        uuid agent_id FK
        uuid agent_version_id FK
        varchar status
        varchar trace_id
        timestamptz started_at
        timestamptz completed_at
    }
    TOOL_EXECUTION {
        uuid id PK
        uuid tenant_id FK
        uuid agent_run_id FK
        uuid tool_definition_id FK
        varchar status
        jsonb redacted_input
        jsonb redacted_output
        timestamptz executed_at
    }
    ACTION_APPROVAL {
        uuid id PK
        uuid tenant_id FK
        uuid conversation_id FK
        uuid tool_execution_id FK
        uuid requested_by_membership_id FK
        uuid decided_by_membership_id FK
        varchar action_type
        varchar status
        timestamptz decided_at
    }
    DOMAIN_AUDIT_EVENT {
        uuid id PK
        uuid tenant_id FK
        uuid actor_membership_id FK
        varchar event_type
        varchar entity_type
        uuid entity_id
        jsonb redacted_payload
        timestamptz created_at
    }

    USER ||--o{ TENANT_MEMBERSHIP : joins
    TENANT ||--o{ TENANT_MEMBERSHIP : has_members
    TENANT_MEMBERSHIP ||--o{ TENANT_OWNERSHIP : holds
    TENANT ||--o{ TENANT_OWNERSHIP : ownership_history
    TENANT ||--o{ TENANT_INVITATION : invites
    TENANT_MEMBERSHIP ||--o{ TENANT_INVITATION : invited_by
    TENANT ||--o{ TENANT_GROUP : owns
    TENANT_GROUP ||--o{ GROUP_MEMBERSHIP : contains
    TENANT_MEMBERSHIP ||--o{ GROUP_MEMBERSHIP : joins
    TENANT ||--o{ TENANT_TEAM : owns
    TENANT_TEAM ||--o{ TEAM_MEMBERSHIP : contains
    TENANT_MEMBERSHIP ||--o{ TEAM_MEMBERSHIP : joins
    TENANT ||--o{ TENANT_ROLE : defines
    TENANT_ROLE ||--o{ ROLE_PERMISSION_GRANT : receives
    PERMISSION_DEFINITION ||--o{ ROLE_PERMISSION_GRANT : granted_by
    TENANT_MEMBERSHIP ||--o{ MEMBERSHIP_ROLE : receives
    TENANT_ROLE ||--o{ MEMBERSHIP_ROLE : assigned_directly
    TENANT_GROUP ||--o{ GROUP_ROLE : receives
    TENANT_ROLE ||--o{ GROUP_ROLE : assigned_to_group
    TENANT ||--o{ AUTHORIZATION_AUDIT_EVENT : records
    TENANT_MEMBERSHIP ||--o{ AUTHORIZATION_AUDIT_EVENT : actor
    PERMISSION_DEFINITION ||--o{ NAVIGATION_DEFINITION : gates
    PERMISSION_DEFINITION ||--o{ DASHBOARD_WIDGET_DEFINITION : gates
    TENANT ||--o{ TENANT_DASHBOARD : configures
    TENANT_DASHBOARD ||--o{ TENANT_DASHBOARD_WIDGET : contains
    DASHBOARD_WIDGET_DEFINITION ||--o{ TENANT_DASHBOARD_WIDGET : defines
    TENANT ||--o{ CUSTOMER : owns
    TENANT ||--o{ CHANNEL_CONNECTION : configures
    TENANT ||--o{ INTEGRATION_CONNECTION : configures
    TENANT ||--o{ AGENT : owns
    AGENT ||--o{ AGENT_VERSION : versions
    AGENT_VERSION ||--o{ AGENT_TOOL : enables
    TOOL_DEFINITION ||--o{ AGENT_TOOL : configures
    AGENT ||--o{ KNOWLEDGE_SOURCE : uses
    KNOWLEDGE_SOURCE ||--o{ KNOWLEDGE_INGESTION_JOB : schedules
    KNOWLEDGE_SOURCE ||--o{ KNOWLEDGE_DOCUMENT : contains
    KNOWLEDGE_DOCUMENT ||--o{ KNOWLEDGE_CHUNK : splits_into
    CUSTOMER ||--o{ CONVERSATION : starts
    AGENT ||--o{ CONVERSATION : handles
    CHANNEL_CONNECTION ||--o{ CONVERSATION : receives
    TENANT_MEMBERSHIP ||--o{ CONVERSATION : assigned_to
    TENANT_TEAM ||--o{ CONVERSATION : assigned_team
    CONVERSATION ||--o{ MESSAGE : contains
    TENANT_MEMBERSHIP ||--o{ MESSAGE : sends
    CONVERSATION ||--o{ HUMAN_ESCALATION : escalates
    TENANT_MEMBERSHIP ||--o{ HUMAN_ESCALATION : assigned_to
    CONVERSATION ||--o{ AGENT_RUN : triggers
    AGENT ||--o{ AGENT_RUN : executes
    AGENT_VERSION ||--o{ AGENT_RUN : runs_version
    AGENT_RUN ||--o{ TOOL_EXECUTION : invokes
    TOOL_DEFINITION ||--o{ TOOL_EXECUTION : executes
    TOOL_EXECUTION ||--o{ ACTION_APPROVAL : may_require
    CONVERSATION ||--o{ ACTION_APPROVAL : context
    TENANT ||--o{ DOMAIN_AUDIT_EVENT : records
    TENANT_MEMBERSHIP ||--o{ DOMAIN_AUDIT_EVENT : actor
```