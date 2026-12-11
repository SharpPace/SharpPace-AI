from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("knowledge", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE knowledge_knowledgesource
                    ADD CONSTRAINT knowledge_source_tenant_kb_fk
                    FOREIGN KEY (organisation_id, knowledge_base_id)
                    REFERENCES knowledge_knowledgebase (organisation_id, id)
                    ON DELETE CASCADE;
                ALTER TABLE knowledge_knowledgedocument
                    ADD CONSTRAINT knowledge_document_tenant_source_fk
                    FOREIGN KEY (organisation_id, source_id)
                    REFERENCES knowledge_knowledgesource (organisation_id, id)
                    ON DELETE CASCADE;
                ALTER TABLE knowledge_knowledgeingestionjob
                    ADD CONSTRAINT knowledge_job_tenant_source_fk
                    FOREIGN KEY (organisation_id, source_id)
                    REFERENCES knowledge_knowledgesource (organisation_id, id)
                    ON DELETE CASCADE;
                ALTER TABLE knowledge_knowledgeingestionjob
                    ADD CONSTRAINT knowledge_job_tenant_document_fk
                    FOREIGN KEY (organisation_id, document_id)
                    REFERENCES knowledge_knowledgedocument (organisation_id, id)
                    ON DELETE CASCADE;
            """,
            reverse_sql="""
                ALTER TABLE knowledge_knowledgeingestionjob
                    DROP CONSTRAINT knowledge_job_tenant_document_fk;
                ALTER TABLE knowledge_knowledgeingestionjob
                    DROP CONSTRAINT knowledge_job_tenant_source_fk;
                ALTER TABLE knowledge_knowledgedocument
                    DROP CONSTRAINT knowledge_document_tenant_source_fk;
                ALTER TABLE knowledge_knowledgesource
                    DROP CONSTRAINT knowledge_source_tenant_kb_fk;
            """,
        ),
    ]
