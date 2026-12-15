"""Serializers for authentication, profile, password updates, and addresses."""
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import Address
from .permissions import IsSuperAdmin

User = get_user_model()


class UserProfileSerializer(serializers.ModelSerializer):
    """Read/update authenticated user profile (role is protected from self-escalation)."""

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "phone",
            "role",
            "is_active",
            "date_joined",
        ]
        read_only_fields = ["id", "username", "role", "is_active", "date_joined"]


class AdminUserSerializer(serializers.ModelSerializer):
    """Admin view for listing/managing users and activation status."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request and not IsSuperAdmin().has_permission(request, None):
            self.fields["role"].read_only = True

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "phone",
            "role",
            "is_active",
            "date_joined",
        ]
        read_only_fields = ["id", "date_joined"]


class RegisterSerializer(serializers.ModelSerializer):
    """Public registration endpoint (always creates CUSTOMER accounts)."""

    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ["id", "username", "email", "password", "first_name", "last_name", "phone"]
        read_only_fields = ["id"]

    def validate_password(self, value: str) -> str:
        validate_password(value)
        return value

    def create(self, validated_data: dict):
        password = validated_data.pop("password")
        return User.objects.create_user(
            password=password,
            role=User.Role.CUSTOMER,
            is_active=True,
            **validated_data,
        )


class ChangePasswordSerializer(serializers.Serializer):
    """Change password for the currently authenticated user."""

    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True, min_length=8)

    def validate_new_password(self, value: str) -> str:
        validate_password(value)
        return value


class PasswordResetRequestSerializer(serializers.Serializer):
    """Request a password reset token for a registered email."""

    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    """Confirm password reset using uid and token."""

    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True, min_length=8)

    def validate_new_password(self, value: str) -> str:
        validate_password(value)
        return value


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(required=False, allow_blank=True)


class DetailResponseSerializer(serializers.Serializer):
    detail = serializers.CharField()


class AddressSerializer(serializers.ModelSerializer):
    """Customer shipping/billing address serializer."""

    class Meta:
        model = Address
        fields = [
            "id",
            "label",
            "full_name",
            "phone",
            "line1",
            "line2",
            "city",
            "state",
            "postal_code",
            "country",
            "is_default",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]