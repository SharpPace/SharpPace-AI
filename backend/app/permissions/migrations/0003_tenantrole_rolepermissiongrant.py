import uuid

import django.db.models.deletion
from django.db import migrations, models
from django.db.models.functions import Lower


class Migration(migrations.Migration):
    dependencies = [
        ("organisations", "0001_initial"),
        ("permissions", "0002_seed_permission_catalogue"),
    ]

    operations = [
        migrations.CreateModel(
            name="TenantRole",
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
                ("name", models.CharField(max_length=100)),
                ("role_key", models.SlugField(max_length=64)),
                ("description", models.CharField(blank=True, max_length=255)),
                (
                    "status",
                    models.CharField(
                        choices=[("active", "Active"), ("archived", "Archived")],
                        default="active",
                        max_length=16,
                    ),
                ),
                ("is_system", models.BooleanField(default=False)),
                ("version", models.PositiveIntegerField(default=1)),
                (
                    "organisation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="roles",
                        to="organisations.organisation",
                    ),
                ),
            ],
            options={"ordering": ["role_key"]},
        ),
        migrations.CreateModel(
            name="RolePermissionGrant",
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
                (
                    "data_scope",
                    models.CharField(
                        choices=[
                            ("tenant", "Tenant"),
                            ("team", "Team"),
                            ("assigned", "Assigned"),
                            ("own", "Own"),
                        ],
                        default="tenant",
                        max_length=16,
                    ),
                ),
                (
                    "organisation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="role_grants",
                        to="organisations.organisation",
                    ),
                ),
                (
                    "permission",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="grants",
                        to="permissions.permissiondefinition",
                    ),
                ),
                (
                    "role",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="grants",
                        to="permissions.tenantrole",
                    ),
                ),
            ],
            options={"ordering": ["role", "permission"]},
        ),
        migrations.AddConstraint(
            model_name="tenantrole",
            constraint=models.UniqueConstraint(
                Lower("role_key"), "organisation", name="tenant_role_org_key_unique"
            ),
        ),
        migrations.AddConstraint(
            model_name="tenantrole",
            constraint=models.CheckConstraint(
                condition=models.Q(status__in=["active", "archived"]),
                name="tenant_role_status_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="tenantrole",
            index=models.Index(
                fields=["organisation", "status"], name="tenant_role_org_status_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="rolepermissiongrant",
            constraint=models.UniqueConstraint(
                fields=("organisation", "role", "permission", "data_scope"),
                name="role_permission_grant_unique",
            ),
        ),
        migrations.AddConstraint(
            model_name="rolepermissiongrant",
            constraint=models.CheckConstraint(
                condition=models.Q(data_scope__in=["tenant", "team", "assigned", "own"]),
                name="role_permission_grant_scope_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="rolepermissiongrant",
            index=models.Index(fields=["organisation", "role"], name="role_grant_org_role_idx"),
        ),
    ]
