from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("agents", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE agents_agentversion
                    ADD CONSTRAINT agents_agentversion_tenant_agent_fk
                    FOREIGN KEY (organisation_id, agent_id)
                    REFERENCES agents_agent (organisation_id, id)
                    ON DELETE CASCADE;
            """,
            reverse_sql="""
                ALTER TABLE agents_agentversion
                    DROP CONSTRAINT agents_agentversion_tenant_agent_fk;
            """,
        ),
    ]
