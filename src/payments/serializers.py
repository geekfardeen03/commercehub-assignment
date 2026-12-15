"""Serializers for payment initiation, history, refunds, and webhook callbacks."""
from rest_framework import serializers

from .models import Payment


class PaymentInitiateSerializer(serializers.Serializer):
    """Input payload for initiating a simulated payment against an order."""

    order_id = serializers.IntegerField(min_value=1)
    idempotency_key = serializers.CharField(max_length=128, required=False, allow_blank=True)
    simulate_outcome = serializers.ChoiceField(
        choices=[Payment.Status.SUCCEEDED, Payment.Status.FAILED],
        default=Payment.Status.SUCCEEDED,
    )


class PaymentSerializer(serializers.ModelSerializer):
    """Read serializer for payment records and history."""

    order_number = serializers.CharField(source="order.order_number", read_only=True)
    order_status = serializers.CharField(source="order.status", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "order",
            "order_number",
            "order_status",
            "user",
            "username",
            "transaction_reference",
            "idempotency_key",
            "amount",
            "currency",
            "status",
            "provider",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class RefundSerializer(serializers.Serializer):
    """Input payload for refunding a succeeded payment."""

    transaction_reference = serializers.CharField(max_length=64)
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class PaymentWebhookSerializer(serializers.Serializer):
    """Input payload for simulated payment gateway webhook callbacks."""

    event_id = serializers.CharField(max_length=128)
    event_type = serializers.CharField(max_length=64)
    transaction_reference = serializers.CharField(max_length=64)
    payload = serializers.JSONField(required=False, default=dict)