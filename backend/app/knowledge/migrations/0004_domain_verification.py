"""Task 7.02b: per-domain ownership challenges for website sources.

Schema change proposed for owner review (CLAUDE.md section 4 item 10).
Rollback: drop the table (section 6).
"""

import uuid

import django.db.models.deletion
from django.db import migrations, models

import core.tenancy


class Migration(migrations.Migration):
    dependencies = [
        ("organisations", "0004_organisationownership"),
        ("knowledge", "0003_website_pages"),
    ]

    operations = [
        migrations.CreateModel(
            name="KnowledgeDomainVerification",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("public_id", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("domain", models.CharField(max_length=253)),
                ("token", models.CharField(blank=True, default="", max_length=64)),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                ("last_checked_at", models.DateTimeField(blank=True, null=True)),
                ("last_reason", models.CharField(blank=True, default="", max_length=32)),
                ("verified_at", models.DateTimeField(blank=True, null=True)),
                (
                    "organisation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="%(app_label)s_%(class)s_set",
                        to="organisations.organisation",
                    ),
                ),
                (
                    "source",
                    models.ForeignKey(
                        db_constraint=False,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="domain_verifications",
                        to="knowledge.knowledgesource",
                    ),
                ),
            ],
            options={"ordering": ["domain"]},
            managers=[
                ("objects", core.tenancy.TenantManager()),
            ],
        ),
        migrations.AddConstraint(
            model_name="knowledgedomainverification",
            constraint=models.UniqueConstraint(
                fields=("organisation", "source", "domain"),
                name="kdomver_src_domain_unique",
            ),
        ),
        migrations.AddConstraint(
            model_name="knowledgedomainverification",
            constraint=models.CheckConstraint(
                condition=models.Q(attempts__lte=10),
                name="kdomver_attempts_capped",
            ),
        ),
        migrations.AddConstraint(
            model_name="knowledgedomainverification",
            constraint=models.CheckConstraint(
                condition=~models.Q(domain=""),
                name="kdomver_domain_present",
            ),
        ),
    ]
