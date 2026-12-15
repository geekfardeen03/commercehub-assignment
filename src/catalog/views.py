"""API views for categories and products with search, filtering, sorting, and pagination."""
from django.db import transaction
from rest_framework import viewsets

from accounts.permissions import IsAdminOrReadOnly
from inventory.models import StockItem
from .models import Category, Product
from .serializers import CategorySerializer, ProductSerializer


class CategoryViewSet(viewsets.ModelViewSet):
    """List/retrieve active categories publicly; create/update/deactivate for admins."""

    serializer_class = CategorySerializer
    permission_classes = [IsAdminOrReadOnly]
    search_fields = ["name", "slug"]
    filterset_fields = ["is_active", "parent"]
    ordering_fields = ["id", "name", "created_at"]

    def get_queryset(self):
        qs = Category.objects.select_related("parent").all()
        user = self.request.user
        if not (user and user.is_authenticated and getattr(user, "is_admin_staff", False)):
            qs = qs.filter(is_active=True)
        return qs


class ProductViewSet(viewsets.ModelViewSet):
    """List/retrieve active products publicly; full CRUD/deactivation for admins."""

    serializer_class = ProductSerializer
    permission_classes = [IsAdminOrReadOnly]
    search_fields = ["name", "sku", "description"]
    filterset_fields = ["category", "is_active"]
    ordering_fields = ["id", "price", "name", "created_at"]

    def get_queryset(self):
        qs = (
            Product.objects.select_related("category", "stock_item")
            .all()
        )
        user = self.request.user
        if not (user and user.is_authenticated and getattr(user, "is_admin_staff", False)):
            qs = qs.filter(is_active=True, category__is_active=True)
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        product = serializer.save()
        StockItem.objects.get_or_create(product=product)