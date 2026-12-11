from django.db import migrations


class Migration(migrations.Migration):
    """OB-2 composite tenant foreign keys for Conversation (Task 4.08).

    Default referential action (NO ACTION) matches the PROTECT on_delete: a
    referenced agent, customer or membership cannot be deleted while a
    conversation points at it.
    """

    dependencies = [
        ("conversations", "0002_conversation"),
        ("organisations", "0005_membership_org_id_key"),
        ("agents", "0003_agent_active_version"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE conversations_conversation
                    ADD CONSTRAINT conversation_tenant_agent_fk
                    FOREIGN KEY (organisation_id, agent_id)
                    REFERENCES agents_agent (organisation_id, id);
                ALTER TABLE conversations_conversation
                    ADD CONSTRAINT conversation_tenant_customer_fk
                    FOREIGN KEY (organisation_id, customer_id)
                    REFERENCES conversations_customerrecord (organisation_id, id);
                ALTER TABLE conversations_conversation
                    ADD CONSTRAINT conversation_tenant_assignee_fk
                    FOREIGN KEY (organisation_id, assigned_to_id)
                    REFERENCES organisations_organisationmembership (organisation_id, id)
                    MATCH SIMPLE;
            """,
            reverse_sql="""
                ALTER TABLE conversations_conversation DROP CONSTRAINT conversation_tenant_assignee_fk;
                ALTER TABLE conversations_conversation DROP CONSTRAINT conversation_tenant_customer_fk;
                ALTER TABLE conversations_conversation DROP CONSTRAINT conversation_tenant_agent_fk;
            """,
        ),
    ]
