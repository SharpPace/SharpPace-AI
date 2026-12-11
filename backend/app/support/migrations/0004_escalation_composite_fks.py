from django.db import migrations


class Migration(migrations.Migration):
    """OB-2 composite tenant foreign keys for HumanEscalation and ApprovalRequest (Task 4.12).

    Default referential action (NO ACTION) matches PROTECT. MATCH SIMPLE (the
    default) lets a NULL ticket, assignee, escalation or decider skip the check.
    """

    dependencies = [
        ("support", "0003_escalation_approval"),
        ("conversations", "0005_message_composite_fks"),
        ("organisations", "0005_membership_org_id_key"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE support_humanescalation
                    ADD CONSTRAINT escalation_tenant_conversation_fk
                    FOREIGN KEY (organisation_id, conversation_id)
                    REFERENCES conversations_conversation (organisation_id, id);
                ALTER TABLE support_humanescalation
                    ADD CONSTRAINT escalation_tenant_ticket_fk
                    FOREIGN KEY (organisation_id, ticket_id)
                    REFERENCES support_supportticket (organisation_id, id);
                ALTER TABLE support_humanescalation
                    ADD CONSTRAINT escalation_tenant_assignee_fk
                    FOREIGN KEY (organisation_id, assigned_to_id)
                    REFERENCES organisations_organisationmembership (organisation_id, id);
                ALTER TABLE support_approvalrequest
                    ADD CONSTRAINT approval_tenant_conversation_fk
                    FOREIGN KEY (organisation_id, conversation_id)
                    REFERENCES conversations_conversation (organisation_id, id);
                ALTER TABLE support_approvalrequest
                    ADD CONSTRAINT approval_tenant_escalation_fk
                    FOREIGN KEY (organisation_id, escalation_id)
                    REFERENCES support_humanescalation (organisation_id, id);
                ALTER TABLE support_approvalrequest
                    ADD CONSTRAINT approval_tenant_decider_fk
                    FOREIGN KEY (organisation_id, decided_by_id)
                    REFERENCES organisations_organisationmembership (organisation_id, id);
            """,
            reverse_sql="""
                ALTER TABLE support_approvalrequest DROP CONSTRAINT approval_tenant_decider_fk;
                ALTER TABLE support_approvalrequest DROP CONSTRAINT approval_tenant_escalation_fk;
                ALTER TABLE support_approvalrequest DROP CONSTRAINT approval_tenant_conversation_fk;
                ALTER TABLE support_humanescalation DROP CONSTRAINT escalation_tenant_assignee_fk;
                ALTER TABLE support_humanescalation DROP CONSTRAINT escalation_tenant_ticket_fk;
                ALTER TABLE support_humanescalation DROP CONSTRAINT escalation_tenant_conversation_fk;
            """,
        ),
    ]
