import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="PermissionDefinition",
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
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "public_id",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                ("permission_key", models.CharField(max_length=100, unique=True)),
                ("resource", models.CharField(max_length=50)),
                ("action", models.CharField(max_length=50)),
                ("description", models.CharField(blank=True, max_length=255)),
                (
                    "risk_level",
                    models.CharField(
                        choices=[("low", "Low"), ("medium", "Medium"), ("high", "High")],
                        default="low",
                        max_length=8,
                    ),
                ),
                ("is_sensitive", models.BooleanField(default=False)),
                ("is_delegable", models.BooleanField(default=True)),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={
                "ordering": ["permission_key"],
            },
        ),
        migrations.AddConstraint(
            model_name="permissiondefinition",
            constraint=models.CheckConstraint(
                condition=models.Q(risk_level__in=["low", "medium", "high"]),
                name="permission_definition_risk_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="permissiondefinition",
            index=models.Index(fields=["resource"], name="permission_resource_idx"),
        ),
    ]
