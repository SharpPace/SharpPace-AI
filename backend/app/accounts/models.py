"""Models for the `accounts` app (Task 2.09). Holds sign-in provider links only."""

from django.conf import settings
from django.db import models


class SocialAccount(models.Model):
    """Links a sign-in provider subject to a user (G5).

    `uid` is the provider's subject identifier (Google `sub`). Each provider and
    subject pair links to at most one account.
    """

    PROVIDER_GOOGLE = "google"
    PROVIDER_CHOICES = [(PROVIDER_GOOGLE, "Google")]

    provider = models.CharField(max_length=32, choices=PROVIDER_CHOICES)
    uid = models.CharField(max_length=255)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="social_accounts",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "uid"],
                name="accounts_social_provider_uid_unique",
            ),
        ]

    def __str__(self):
        return f"{self.provider}:{self.uid}"
