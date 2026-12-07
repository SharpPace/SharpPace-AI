"""Serializers for the `accounts` app (Task 2.09). Validate input only."""

from rest_framework import serializers


class GoogleSignInSerializer(serializers.Serializer):
    """Input for Google sign-in (G1). The service checks the token."""

    id_token = serializers.CharField(max_length=4096, trim_whitespace=True)
