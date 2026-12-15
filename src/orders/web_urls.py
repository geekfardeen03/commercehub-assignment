"""URL routes for customer storefront, checkout/orders UI, and admin dashboard."""
from django.urls import path

from .web_views import (
    admin_dashboard_page,
    admin_export_csv_page,
    account_page,
    admin_inventory_page,
    cart_and_checkout_page,
    login_page,
    logout_page,
    order_detail_page,
    orders_list_page,
    register_page,
    storefront_page,
)

urlpatterns = [
    path("", storefront_page, name="web-storefront"),
    path("login/", login_page, name="web-login"),
    path("register/", register_page, name="web-register"),
    path("logout/", logout_page, name="web-logout"),
    path("account/", account_page, name="web-account"),
    path("cart/", cart_and_checkout_page, name="web-cart"),
    path("orders/", orders_list_page, name="web-orders"),
    path("orders/<int:order_id>/", order_detail_page, name="web-order-detail"),
    path("dashboard/", admin_dashboard_page, name="web-admin-dashboard"),
    path("dashboard/inventory/", admin_inventory_page, name="web-admin-inventory"),
    path("dashboard/export-csv/", admin_export_csv_page, name="web-admin-export-csv"),
]