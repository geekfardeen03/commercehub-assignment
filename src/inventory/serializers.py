"""Serializers for inventory stock levels, adjustments, and movement history."""
from rest_framework import serializers

from .models import StockItem, StockMovement


class StockItemSerializer(serializers.ModelSerializer):
    """Admin view of on-hand, reserved, and available stock per product."""

    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_is_active = serializers.BooleanField(source="product.is_active", read_only=True)
    available_quantity = serializers.IntegerField(read_only=True)
    is_low_stock = serializers.BooleanField(read_only=True)

    class Meta:
        model = StockItem
        fields = [
            "id",
            "product",
            "product_sku",
            "product_name",
            "product_is_active",
            "quantity_on_hand",
            "quantity_reserved",
            "available_quantity",
            "low_stock_threshold",
            "is_low_stock",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "product",
            "product_sku",
            "product_name",
            "product_is_active",
            "quantity_reserved",
            "available_quantity",
            "is_low_stock",
            "updated_at",
        ]


class StockAdjustSerializer(serializers.Serializer):
    """Input payload for adjusting on-hand stock with an audit reason."""

    product_id = serializers.IntegerField(min_value=1)
    on_hand_delta = serializers.IntegerField()
    reason = serializers.ChoiceField(
        choices=[
            StockMovement.Reason.RESTOCK,
            StockMovement.Reason.ADMIN_ADJUSTMENT,
        ],
        default=StockMovement.Reason.ADMIN_ADJUSTMENT,
    )
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    note = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class StockMovementSerializer(serializers.ModelSerializer):
    """Read-only serializer for immutable stock ledger entries."""

    product_sku = serializers.CharField(source="stock_item.product.sku", read_only=True)
    product_name = serializers.CharField(source="stock_item.product.name", read_only=True)
    actor_username = serializers.CharField(source="actor.username", read_only=True, default=None)

    class Meta:
        model = StockMovement
        fields = [
            "id",
            "stock_item",
            "product_sku",
            "product_name",
            "actor",
            "actor_username",
            "reason",
            "on_hand_delta",
            "reserved_delta",
            "on_hand_after",
            "reserved_after",
            "reference",
            "note",
            "created_at",
        ]
        read_only_fields = fields