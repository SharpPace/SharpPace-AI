from django.db import migrations


class Migration(migrations.Migration):
    """OB-2 composite tenant foreign keys for SupportTicket (Task 4.11).

    Default referential action (NO ACTION) matches PROTECT. MATCH SIMPLE (the
    default) lets a NULL conversation or assignee skip the check.
    """

    dependencies = [
        ("support", "0001_support_ticket"),
        ("conversations", "0005_message_composite_fks"),
        ("organisations", "0005_membership_org_id_key"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE support_supportticket
                    ADD CONSTRAINT ticket_tenant_conversation_fk
                    FOREIGN KEY (organisation_id, conversation_id)
                    REFERENCES conversations_conversation (organisation_id, id);
                ALTER TABLE support_supportticket
                    ADD CONSTRAINT ticket_tenant_customer_fk
                    FOREIGN KEY (organisation_id, customer_id)
                    REFERENCES conversations_customerrecord (organisation_id, id);
                ALTER TABLE support_supportticket
                    ADD CONSTRAINT ticket_tenant_assignee_fk
                    FOREIGN KEY (organisation_id, assigned_to_id)
                    REFERENCES organisations_organisationmembership (organisation_id, id);
            """,
            reverse_sql="""
                ALTER TABLE support_supportticket DROP CONSTRAINT ticket_tenant_assignee_fk;
                ALTER TABLE support_supportticket DROP CONSTRAINT ticket_tenant_customer_fk;
                ALTER TABLE support_supportticket DROP CONSTRAINT ticket_tenant_conversation_fk;
            """,
        ),
    ]
