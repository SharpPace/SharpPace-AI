"""Serializers for the `user` app (Tasks 2.02 to 2.08).

Validate input and shape output. Business rules live in user/services.py.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from user.models import normalize_email
from user.services import user_for_reset_link


def _password_field():
    return serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        style={"input_type": "password"},
    )


def check_password_rules(password, user, field):
    """Run AUTH_PASSWORD_VALIDATORS and raise a DRF field error under `field` (P2).

    Shared by registration, password change and reset confirmation, so all three
    apply the same rules.
    """
    try:
        validate_password(password, user=user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({field: list(exc.messages)}) from exc


class AccountSerializer(serializers.Serializer):
    """Output shape for an account. Used by registration and login."""

    email = serializers.EmailField(max_length=254)
    public_id = serializers.UUIDField(read_only=True)


class ProfileSerializer(AccountSerializer):
    """Output shape for the signed-in profile (M1, M6)."""

    is_verified = serializers.BooleanField(read_only=True)


class ProfileUpdateSerializer(serializers.Serializer):
    """Input for a profile update (M2, M3). Only the email and the current password are read."""

    email = serializers.EmailField(max_length=254)
    current_password = _password_field()


class RegisterSerializer(AccountSerializer):
    password = _password_field()

    def validate_email(self, value):
        normalized = normalize_email(value)
        if get_user_model().objects.filter(email=normalized).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return normalized

    def validate(self, attrs):
        candidate = get_user_model()(email=attrs["email"])
        check_password_rules(attrs["password"], candidate, "password")
        return attrs


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = _password_field()


class PasswordChangeSerializer(serializers.Serializer):
    current_password = _password_field()
    new_password = _password_field()

    def validate(self, attrs):
        check_password_rules(attrs["new_password"], self.context["request"].user, "new_password")
        return attrs


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=128)
    token = serializers.CharField(max_length=256)
    new_password = _password_field()

    def validate(self, attrs):
        # Raises InvalidResetLinkError for any invalid link, before the password is checked.
        user = user_for_reset_link(uid=attrs["uid"], token=attrs["token"])
        check_password_rules(attrs["new_password"], user, "new_password")
        attrs["user"] = user
        return attrs


class VerifyEmailSerializer(serializers.Serializer):
    """Input for the verification link (V6). The service checks the link."""

    uid = serializers.CharField(max_length=128)
    token = serializers.CharField(max_length=512)
