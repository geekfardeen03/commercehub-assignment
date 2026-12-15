"""Serializers for shopping cart items, coupons, and checkout."""
from decimal import Decimal

from rest_framework import serializers

from .models import Cart, CartItem, Coupon


class CartItemWriteSerializer(serializers.Serializer):
    """Input serializer for adding or updating a product quantity in the cart."""

    product_id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=0)


class CartItemReadSerializer(serializers.ModelSerializer):
    """Read serializer for cart line items."""

    sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    unit_price = serializers.DecimalField(source="product.price", max_digits=12, decimal_places=2, read_only=True)
    line_total = serializers.SerializerMethodField()

    class Meta:
        model = CartItem
        fields = ["id", "product", "sku", "product_name", "unit_price", "quantity", "line_total", "added_at"]
        read_only_fields = fields

    def get_line_total(self, obj: CartItem) -> Decimal:
        return obj.product.price * obj.quantity


class ApplyCouponSerializer(serializers.Serializer):
    """Input serializer for applying a coupon code to the current cart."""

    code = serializers.CharField(max_length=40)


class CouponSerializer(serializers.ModelSerializer):
    """Admin serializer for creating/managing coupons."""

    class Meta:
        model = Coupon
        fields = [
            "id",
            "code",
            "discount_type",
            "discount_value",
            "min_order_amount",
            "max_uses",
            "used_count",
            "valid_from",
            "valid_until",
            "is_active",
        ]
        read_only_fields = ["id", "used_count"]


class CartReadSerializer(serializers.ModelSerializer):
    """Cart serializer including server-computed subtotal, discount, and total."""

    items = CartItemReadSerializer(many=True, read_only=True)
    coupon_code = serializers.CharField(source="coupon.code", read_only=True, default=None)
    subtotal = serializers.SerializerMethodField()
    discount = serializers.SerializerMethodField()
    total = serializers.SerializerMethodField()
    coupon_message = serializers.SerializerMethodField()

    class Meta:
        model = Cart
        fields = [
            "id",
            "items",
            "coupon_code",
            "coupon_message",
            "subtotal",
            "discount",
            "total",
            "updated_at",
        ]
        read_only_fields = fields

    def _summary(self, obj: Cart):
        if not hasattr(self, "_cached_summary"):
            from .services import compute_cart_summary

            self._cached_summary = compute_cart_summary(obj)
        return self._cached_summary

    def get_subtotal(self, obj: Cart) -> Decimal:
        return self._summary(obj).subtotal

    def get_discount(self, obj: Cart) -> Decimal:
        return self._summary(obj).discount

    def get_total(self, obj: Cart) -> Decimal:
        return self._summary(obj).total

    def get_coupon_message(self, obj: Cart) -> str:
        return self._summary(obj).coupon_message