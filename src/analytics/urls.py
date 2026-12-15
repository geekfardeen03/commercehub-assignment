"""URL routes for admin dashboard summary, reports, and CSV export."""
from django.urls import path

from .views import AdminDashboardView, AdminOrdersExportCSVView, AdminReportsView

urlpatterns = [
    path("dashboard/", AdminDashboardView.as_view(), name="admin-dashboard"),
    path("reports/", AdminReportsView.as_view(), name="admin-reports"),
    path("orders/export/csv/", AdminOrdersExportCSVView.as_view(), name="admin-orders-export-csv"),
]