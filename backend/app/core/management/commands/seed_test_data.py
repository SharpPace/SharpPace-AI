"""Create local test users for development. Refuses to run unless DEBUG is on.

Accounts use the reserved `example.com` domain and are marked verified, so they can
sign in straight away. Existing accounts are left unchanged, so the command is safe
to run repeatedly. Passwords are either the one passed with --password or a random
one printed once to stdout. Nothing is written to a file.
"""

import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

TEST_USERS = [
    "test.owner@example.com",
    "test.member@example.com",
    "test.viewer@example.com",
]


class Command(BaseCommand):
    help = "Create local test users (development only, DEBUG must be on)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            default=None,
            help="Password for every test user. Omit to generate a random one.",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_test_data only runs with DJANGO_DEBUG=true.")

        user_model = get_user_model()
        password = options["password"] or secrets.token_urlsafe(18)
        generated = options["password"] is None

        created = 0
        for email in TEST_USERS:
            if user_model.objects.filter(email__iexact=email).exists():
                self.stdout.write(f"Exists, skipped: {email}")
                continue
            user_model.objects.create_user(email=email, password=password, is_verified=True)
            created += 1
            self.stdout.write(self.style.SUCCESS(f"Created: {email}"))

        if created and generated:
            self.stdout.write(f"Generated password for new test users: {password}")
        self.stdout.write(self.style.SUCCESS(f"Done. {created} created."))
