"""Serializers for the `user` app (Tasks 2.02 and 2.03).

Validate input and shape output. Business rules live in user/services.py.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from user.models import normalize_email


def _password_field():
    return serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        style={"input_type": "password"},
    )


class AccountSerializer(serializers.Serializer):
    """Output shape for an account. Used by registration and login."""

    email = serializers.EmailField(max_length=254)
    public_id = serializers.UUIDField(read_only=True)


class RegisterSerializer(AccountSerializer):
    password = _password_field()

    def validate_email(self, value):
        normalized = normalize_email(value)
        if get_user_model().objects.filter(email=normalized).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return normalized

    def validate(self, attrs):
        candidate = get_user_model()(email=attrs["email"])
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc
        return attrs


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = _password_field()
