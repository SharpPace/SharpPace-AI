from django.db import migrations


class Migration(migrations.Migration):
    """OB-2 composite tenant foreign keys for Message (Task 4.09).

    A conversation's messages go with it (CASCADE). The sender membership uses
    the default NO ACTION, matching PROTECT. MATCH SIMPLE (the default) lets a
    NULL sender_membership skip the check.
    """

    dependencies = [
        ("conversations", "0004_message"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE conversations_message
                    ADD CONSTRAINT message_tenant_conversation_fk
                    FOREIGN KEY (organisation_id, conversation_id)
                    REFERENCES conversations_conversation (organisation_id, id)
                    ON DELETE CASCADE;
                ALTER TABLE conversations_message
                    ADD CONSTRAINT message_tenant_sender_fk
                    FOREIGN KEY (organisation_id, sender_membership_id)
                    REFERENCES organisations_organisationmembership (organisation_id, id);
            """,
            reverse_sql="""
                ALTER TABLE conversations_message DROP CONSTRAINT message_tenant_sender_fk;
                ALTER TABLE conversations_message DROP CONSTRAINT message_tenant_conversation_fk;
            """,
        ),
    ]
