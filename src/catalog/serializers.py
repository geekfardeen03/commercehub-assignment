"""Serializers for categories and products."""
from rest_framework import serializers

from .models import Category, Product


class CategorySerializer(serializers.ModelSerializer):
    """Category / subcategory serializer."""

    class Meta:
        model = Category
        fields = [
            "id",
            "name",
            "slug",
            "parent",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate(self, attrs):
        parent = attrs.get("parent", getattr(self.instance, "parent", None))
        if self.instance and parent and parent.pk == self.instance.pk:
            raise serializers.ValidationError({"parent": "A category cannot be its own parent."})
        return attrs


class ProductSerializer(serializers.ModelSerializer):
    """Product serializer with SKU, non-negative price, and live stock availability."""

    category_name = serializers.CharField(source="category.name", read_only=True)
    quantity_on_hand = serializers.IntegerField(source="stock_item.quantity_on_hand", read_only=True)
    quantity_reserved = serializers.IntegerField(source="stock_item.quantity_reserved", read_only=True)
    available_quantity = serializers.IntegerField(source="stock_item.available_quantity", read_only=True)

    class Meta:
        model = Product
        fields = [
            "id",
            "category",
            "category_name",
            "sku",
            "name",
            "slug",
            "description",
            "price",
            "image",
            "is_active",
            "quantity_on_hand",
            "quantity_reserved",
            "available_quantity",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "category_name",
            "quantity_on_hand",
            "quantity_reserved",
            "available_quantity",
            "created_at",
            "updated_at",
        ]

    def validate_category(self, category: Category) -> Category:
        if not category.is_active:
            raise serializers.ValidationError("Selected category is inactive.")
        return category