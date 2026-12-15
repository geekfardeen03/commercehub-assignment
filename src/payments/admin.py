from django.contrib import admin

from .models import Payment, WebhookEventLog


class ReadOnlyAdmin(admin.ModelAdmin):
    readonly_fields = tuple(field.name for field in Payment._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdmin):
    list_display = ("transaction_reference", "order", "user", "amount", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("transaction_reference", "order__order_number", "user__username")


@admin.register(WebhookEventLog)
class WebhookEventLogAdmin(admin.ModelAdmin):
    list_display = ("event_id", "event_type", "transaction_reference", "processed_at")
    list_filter = ("event_type", "processed_at")
    search_fields = ("event_id", "transaction_reference")
    readonly_fields = tuple(field.name for field in WebhookEventLog._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
