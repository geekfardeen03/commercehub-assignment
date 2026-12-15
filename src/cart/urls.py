"""URL routes for shopping cart and coupons."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    ApplyCouponView,
    CartDetailView,
    CartItemDeleteView,
    CartItemUpsertView,
    CouponViewSet,
    RemoveCouponView,
)

router = DefaultRouter()
router.register("coupons", CouponViewSet, basename="coupon")

urlpatterns = [
    path("", CartDetailView.as_view(), name="cart-detail"),
    path("items/", CartItemUpsertView.as_view(), name="cart-item-upsert"),
    path("items/<int:item_id>/", CartItemDeleteView.as_view(), name="cart-item-delete"),
    path("coupon/apply/", ApplyCouponView.as_view(), name="cart-coupon-apply"),
    path("coupon/remove/", RemoveCouponView.as_view(), name="cart-coupon-remove"),
    path("", include(router.urls)),
]