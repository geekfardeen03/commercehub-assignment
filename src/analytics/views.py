"""Admin dashboard KPIs, ORM aggregations, and CSV order export views."""
from django.http import HttpResponse
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema

from accounts.permissions import IsAdminOrSuperAdmin
from orders.models import Order
from .serializers import AdminReportsSerializer, DashboardSummarySerializer
from .services import build_orders_csv, get_dashboard_summary, get_reports_data


class AdminDashboardView(APIView):
    """Real database-backed summary metrics for authorized admins."""

    permission_classes = [IsAuthenticated, IsAdminOrSuperAdmin]

    @extend_schema(responses=DashboardSummarySerializer)
    def get(self, request):
        return Response(get_dashboard_summary(), status=status.HTTP_200_OK)


class AdminReportsView(APIView):
    """Aggregated sales, product, category, status, and customer reports."""

    permission_classes = [IsAuthenticated, IsAdminOrSuperAdmin]

    @extend_schema(responses=AdminReportsSerializer)
    def get(self, request):
        return Response(get_reports_data(), status=status.HTTP_200_OK)


class AdminOrdersExportCSVView(APIView):
    """Download filtered orders as a CSV report (Admin/Super Admin only)."""

    permission_classes = [IsAuthenticated, IsAdminOrSuperAdmin]

    @extend_schema(responses=OpenApiTypes.BINARY)
    def get(self, request):
        qs = Order.objects.all().order_by("-created_at")
        order_status = request.query_params.get("status")
        if order_status:
            qs = qs.filter(status=order_status)

        csv_content = build_orders_csv(qs)
        response = HttpResponse(csv_content, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="orders_report.csv"'
        return response