"""Expire overdue pending approval requests. Run it on a schedule (for example every 5 minutes)."""

from django.core.management.base import BaseCommand

from support.services import expire_stale_approvals


class Command(BaseCommand):
    help = "Mark every overdue pending approval request as expired."

    def handle(self, *args, **options):
        count = expire_stale_approvals()
        self.stdout.write(f"Expired {count} approval request(s).")
