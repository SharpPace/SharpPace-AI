from django.db import migrations


class Migration(migrations.Migration):
    """OB-2 composite tenant foreign key for WidgetConfig (Task 9.05).

    Rollback: `migrate conversations 0005` drops the constraint, then the table.
    """

    dependencies = [
        ("conversations", "0006_widgetconfig"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE conversations_widgetconfig
                    ADD CONSTRAINT widget_tenant_agent_fk
                    FOREIGN KEY (organisation_id, agent_id)
                    REFERENCES agents_agent (organisation_id, id);
            """,
            reverse_sql="""
                ALTER TABLE conversations_widgetconfig DROP CONSTRAINT widget_tenant_agent_fk;
            """,
        ),
    ]
