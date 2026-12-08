import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("audit", "0001_initial"),
        ("organisations", "0002_organisationmembership"),
    ]

    operations = [
        migrations.CreateModel(
            name="AuthorizationAuditEvent",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "public_id",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                ("occurred_at", models.DateTimeField(auto_now_add=True)),
                ("actor_type", models.CharField(default="member", max_length=16)),
                ("event_type", models.CharField(max_length=64)),
                ("target_type", models.CharField(blank=True, max_length=64)),
                ("target_ref", models.CharField(blank=True, max_length=64)),
                ("correlation_id", models.CharField(blank=True, max_length=64)),
                ("context", models.JSONField(blank=True, default=dict)),
                (
                    "actor_membership",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="authorization_audit_events",
                        to="organisations.organisationmembership",
                    ),
                ),
                (
                    "organisation",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="authorization_audit_events",
                        to="organisations.organisation",
                    ),
                ),
            ],
            options={
                "ordering": ["-occurred_at"],
            },
        ),
        migrations.AddIndex(
            model_name="authorizationauditevent",
            index=models.Index(
                fields=["organisation", "occurred_at"],
                name="authz_audit_org_time_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="authorizationauditevent",
            index=models.Index(
                fields=["target_type", "target_ref"],
                name="authz_audit_target_idx",
            ),
        ),
    ]
