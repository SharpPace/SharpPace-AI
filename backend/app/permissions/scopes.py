"""Resource scope values (rbac-design section 4, ERD section 3.3)."""

from django.db import models


class Scope(models.TextChoices):
    TENANT = "tenant", "Tenant"
    TEAM = "team", "Team"
    ASSIGNED = "assigned", "Assigned"
    OWN = "own", "Own"
