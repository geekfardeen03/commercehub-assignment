"""Role-based and object-level permissions for CommerceHub."""
from rest_framework.permissions import BasePermission, SAFE_METHODS


class IsAdminOrSuperAdmin(BasePermission):
    """Allow access only to authenticated ADMIN or SUPER_ADMIN users."""

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and getattr(user, "is_admin_staff", False))


class IsSuperAdmin(BasePermission):
    """Allow access only to SUPER_ADMIN users (or Django superusers)."""

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (getattr(user, "role", None) == "SUPER_ADMIN" or user.is_superuser)
        )


class IsAdminOrReadOnly(BasePermission):
    """Allow read access to anyone; write/mutate access only to Admin/Super Admin."""

    def has_permission(self, request, view) -> bool:
        if request.method in SAFE_METHODS:
            return True
        user = request.user
        return bool(user and user.is_authenticated and getattr(user, "is_admin_staff", False))


class IsOwnerOrAdmin(BasePermission):
    """Ensure non-admin users can only access objects belonging to request.user."""

    def has_object_permission(self, request, view, obj) -> bool:
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if getattr(user, "is_admin_staff", False):
            return True
        owner_id = getattr(obj, "user_id", None)
        if owner_id is not None:
            return owner_id == user.id
        return obj == user