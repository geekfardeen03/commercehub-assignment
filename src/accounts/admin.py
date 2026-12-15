from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import Address, User


def _can_manage_roles(user):
    return user.is_superuser or user.role == User.Role.SUPER_ADMIN


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = ("username", "email", "role", "is_active", "is_staff")
    list_filter = ("role", "is_active", "is_staff")
    search_fields = ("username", "email", "first_name", "last_name")
    fieldsets = DjangoUserAdmin.fieldsets + (
        ("CommerceHub", {"fields": ("role", "phone")}),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        ("CommerceHub", {"fields": ("role", "phone")}),
    )

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if _can_manage_roles(request.user):
            return queryset
        return queryset.exclude(role=User.Role.SUPER_ADMIN).exclude(is_superuser=True)

    def get_fieldsets(self, request, obj=None):
        if _can_manage_roles(request.user):
            return super().get_fieldsets(request, obj)
        fieldsets = super().get_fieldsets(request, obj)
        restricted_fields = {"role", "is_staff", "is_superuser", "groups", "user_permissions"}
        return tuple(
            (
                title,
                {
                    **options,
                    "fields": tuple(
                        field for field in options["fields"] if field not in restricted_fields
                    ),
                },
            )
            for title, options in fieldsets
            if any(field not in restricted_fields for field in options["fields"])
        )

    def has_add_permission(self, request):
        return _can_manage_roles(request.user) and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return _can_manage_roles(request.user) and super().has_delete_permission(request, obj)


@admin.register(Address)
class AddressAdmin(admin.ModelAdmin):
    list_display = ("full_name", "user", "city", "country", "is_default")
    list_filter = ("country", "is_default")
    search_fields = ("full_name", "user__username", "city", "postal_code")
