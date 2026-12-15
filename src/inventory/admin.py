from django.contrib import admin

from .models import StockItem, StockMovement


@admin.register(StockItem)
class StockItemAdmin(admin.ModelAdmin):
    list_display = ("product", "quantity_on_hand", "quantity_reserved", "available_quantity", "low_stock_threshold")
    list_filter = ("product__is_active",)
    search_fields = ("product__name", "product__sku")
    readonly_fields = ("product", "quantity_on_hand", "quantity_reserved", "low_stock_threshold", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("created_at", "stock_item", "reason", "on_hand_delta", "reserved_delta", "actor")
    list_filter = ("reason", "created_at")
    search_fields = ("stock_item__product__sku", "reference", "actor__username")
    readonly_fields = tuple(field.name for field in StockMovement._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
