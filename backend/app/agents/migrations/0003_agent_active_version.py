from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("agents", "0002_agentversion"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE agents_agent
                    ADD CONSTRAINT agents_agent_tenant_active_version_fk
                    FOREIGN KEY (organisation_id, id, active_version_id)
                    REFERENCES agents_agentversion (organisation_id, agent_id, id)
                    ON DELETE SET NULL (active_version_id);
            """,
            reverse_sql="""
                ALTER TABLE agents_agent
                    DROP CONSTRAINT agents_agent_tenant_active_version_fk;
            """,
        ),
    ]
