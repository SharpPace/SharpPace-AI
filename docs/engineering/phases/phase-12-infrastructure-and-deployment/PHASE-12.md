
# PHASE 12 — INFRASTRUCTURE AND DEPLOYMENT

**Objective:** Build independently deployable AWS and GCP environments using Terraform.

## 12.1 Required environments

AWS:

- Development.
- Testing.
- Production.

GCP:

- Development.
- Testing.
- Production.

Each environment must have separate:

- Credentials.
- Secrets.
- Database.
- Redis.
- Storage.
- Network.
- Application configuration.
- Terraform state.

Prefer separate AWS accounts and GCP projects for stronger isolation.

## 12.2 Initial service mapping

| Capability | AWS | GCP |
|---|---|---|
| Frontend | S3 + CloudFront | Cloud Storage + Cloud CDN |
| Django | ECS Fargate | Cloud Run |
| FastAPI | ECS Fargate | Cloud Run |
| Workers | ECS Fargate | Cloud Run jobs/services |
| PostgreSQL | RDS PostgreSQL | Cloud SQL |
| Redis | ElastiCache | Memorystore |
| Object storage | S3 | Cloud Storage |
| Container registry | ECR | Artifact Registry |
| Secrets | Secrets Manager | Secret Manager |
| Monitoring | CloudWatch | Cloud Monitoring |
| Networking | VPC | VPC |

Final service selection must consider cost, availability, security, operational complexity and deployment requirements.

## 12.3 Terraform repository structure

```text
infrastructure/
└── terraform/
    ├── modules/
    │   ├── networking/
    │   ├── database/
    │   ├── redis/
    │   ├── containers/
    │   ├── frontend/
    │   ├── storage/
    │   ├── secrets/
    │   ├── monitoring/
    │   └── security/
    ├── aws/
    │   ├── dev/
    │   ├── test/
    │   └── prod/
    ├── gcp/
    │   ├── dev/
    │   ├── test/
    │   └── prod/
    ├── policies/
    ├── scripts/
    └── README.md
```

## 12.4 Infrastructure tasks

### Task 12.01 — Cloud foundations

- Confirm AWS accounts.
- Confirm GCP projects.
- Define naming conventions.
- Define regions.
- Define tagging and labels.
- Define budget controls.
- Define access boundaries.

### Task 12.02 — Terraform foundation

- Terraform version.
- Provider versions.
- Module conventions.
- Formatting.
- Validation.
- State management.
- State locking where supported.

### Task 12.03 — Remote state

- Separate state per environment.
- Secure state storage.
- Access restrictions.
- State backup.
- State recovery.

### Task 12.04 — Networking modules

- VPC.
- Subnets.
- Routing.
- Security groups or firewall rules.
- Private database connectivity.
- Service ingress.

### Task 12.05 — Database modules

- Managed PostgreSQL.
- Backups.
- Encryption.
- Network restrictions.
- Monitoring.
- Recovery.

### Task 12.06 — Redis modules

- Managed Redis.
- Private connectivity.
- Authentication.
- Encryption.
- Availability.

### Task 12.07 — Container infrastructure

- Registry.
- Runtime.
- Service configuration.
- Health checks.
- Scaling.
- Logging.

### Task 12.08 — Object storage

- Bucket configuration.
- Encryption.
- Access policies.
- Retention.
- Upload constraints.

### Task 12.09 — Secrets management

- Secret creation.
- Access policies.
- Rotation strategy.
- Workload identity.
- Credential isolation.

### Task 12.10 — AWS development environment

Build and validate the AWS development environment.

### Task 12.11 — GCP development environment

Build and validate the GCP development environment.

### Task 12.12 — Development application deployment

Deploy:

- Frontend.
- Django.
- FastAPI.
- Workers.
- Database connectivity.
- Redis connectivity.

### Task 12.13 — Testing environments

Build independent AWS and GCP testing environments.

### Task 12.14 — Production environments

Build production infrastructure with:

- High availability where appropriate.
- Backup and recovery.
- Monitoring.
- Alerting.
- Restricted access.
- Security controls.
- Documented recovery procedures.

### Task 12.15 — CI/CD

Define:

- Build pipeline.
- Test pipeline.
- Image creation.
- Image scanning.
- Deployment approvals.
- Environment promotion.
- Rollback.

Use OIDC or workload identity federation where supported instead of long-lived cloud keys.

### Task 12.16 — Deployment verification

Verify:

- Health checks.
- Database migrations.
- Service connectivity.
- Logs.
- Metrics.
- Alerts.
- Rollback procedures.

### Phase 12 acceptance criteria

- AWS development and testing environments work.
- GCP development and testing environments work.
- Production infrastructure is reviewed and validated.
- Secrets are protected.
- Terraform state is secure.
- Deployment and rollback processes are documented.

**Multi-cloud rule:** Do not introduce active-active database synchronisation as an assumed MVP requirement. AWS and GCP should initially be independently deployable installations with separate databases. Any cross-cloud replication or disaster-recovery design requires a separate architecture decision.

