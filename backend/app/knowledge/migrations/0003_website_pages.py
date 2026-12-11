"""Task 7.02 wiring: one KnowledgeDocument per crawled page (Option A).

Schema change, proposed for owner review (CLAUDE.md section 4 item 10).
Rollback: see the proposal, section 5.
"""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("knowledge", "0002_composite_fks"),
    ]

    operations = [
        migrations.AddField(
            model_name="knowledgedocument",
            name="source_url",
            field=models.CharField(blank=True, default="", max_length=2048),
        ),
        migrations.AddField(
            model_name="knowledgedocument",
            name="fetched_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="knowledgedocument",
            name="crawl_job",
            field=models.ForeignKey(
                blank=True,
                null=True,
                db_constraint=False,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="pages",
                to="knowledge.knowledgeingestionjob",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="knowledgedocument",
            name="kdoc_org_src_sha_active_unique",
        ),
        migrations.AddConstraint(
            model_name="knowledgedocument",
            constraint=models.UniqueConstraint(
                condition=~models.Q(processing_state__in=["superseded", "failed", "deleted"])
                & models.Q(crawl_job__isnull=True),
                fields=("organisation", "source", "content_sha256"),
                name="kdoc_org_src_sha_active_unique",
            ),
        ),
        migrations.AddConstraint(
            model_name="knowledgedocument",
            constraint=models.UniqueConstraint(
                condition=models.Q(crawl_job__isnull=False),
                fields=("crawl_job", "source_url"),
                name="kdoc_page_job_url_unique",
            ),
        ),
        migrations.AddConstraint(
            model_name="knowledgedocument",
            constraint=models.UniqueConstraint(
                condition=models.Q(crawl_job__isnull=False),
                fields=("crawl_job", "content_sha256"),
                name="kdoc_page_job_sha_unique",
            ),
        ),
        migrations.AddConstraint(
            model_name="knowledgedocument",
            constraint=models.CheckConstraint(
                condition=models.Q(crawl_job__isnull=True) | ~models.Q(source_url=""),
                name="kdoc_page_has_url",
            ),
        ),
    ]
