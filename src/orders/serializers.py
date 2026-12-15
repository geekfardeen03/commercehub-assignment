"""Serializers for checkout, order retrieval, status history, and status transitions."""
from rest_framework import serializers

from .models import Order, OrderItem, OrderStatusHistory


class CheckoutSerializer(serializers.Serializer):
    """Input payload for creating an order from the current user's cart."""

    shipping_address_id = serializers.IntegerField(min_value=1)
    billing_address_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    idempotency_key = serializers.CharField(max_length=128, required=False, allow_blank=True)


class OrderItemSerializer(serializers.ModelSerializer):
    """Immutable historical line-item snapshot."""

    class Meta:
        model = OrderItem
        fields = [
            "id",
            "product",
            "product_name_snapshot",
            "product_sku_snapshot",
            "unit_price_snapshot",
            "quantity",
            "line_total",
        ]
        read_only_fields = fields


class OrderStatusHistorySerializer(serializers.ModelSerializer):
    """Audit trail entry for order status transitions."""

    changed_by_username = serializers.CharField(source="changed_by.username", read_only=True, default=None)

    class Meta:
        model = OrderStatusHistory
        fields = [
            "id",
            "from_status",
            "to_status",
            "changed_by",
            "changed_by_username",
            "reason",
            "changed_at",
        ]
        read_only_fields = fields


class OrderSerializer(serializers.ModelSerializer):
    """Full order read serializer with snapshots and status history."""

    items = OrderItemSerializer(many=True, read_only=True)
    status_history = OrderStatusHistorySerializer(many=True, read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = Order
        fields = [
            "id",
            "order_number",
            "user",
            "username",
            "status",
            "coupon_code",
            "subtotal_amount",
            "discount_amount",
            "total_amount",
            "shipping_full_name",
            "shipping_phone",
            "shipping_line1",
            "shipping_line2",
            "shipping_city",
            "shipping_state",
            "shipping_postal_code",
            "shipping_country",
            "billing_full_name",
            "billing_phone",
            "billing_line1",
            "billing_line2",
            "billing_city",
            "billing_state",
            "billing_postal_code",
            "billing_country",
            "items",
            "status_history",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class OrderStatusTransitionSerializer(serializers.Serializer):
    """Input serializer for updating order status (customers can only cancel eligible orders)."""

    status = serializers.ChoiceField(choices=Order.Status.choices)
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")