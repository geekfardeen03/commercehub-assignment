"""Database-backed dashboard metrics and ORM reporting queries."""
import csv
import io
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import F, Q, Sum
from django.db.models.functions import TruncDay, TruncMonth

from catalog.models import Product
from inventory.models import StockItem
from orders.models import Order, OrderItem
from payments.models import Payment

User = get_user_model()

REVENUE_STATUSES = {
    Order.Status.CONFIRMED,
    Order.Status.PROCESSING,
    Order.Status.SHIPPED,
    Order.Status.DELIVERED,
}


def get_dashboard_summary() -> dict:
    """Compute real database-backed KPIs and recent activity for the admin dashboard."""
    total_customers = User.objects.filter(role=User.Role.CUSTOMER).count()
    active_products = Product.objects.filter(is_active=True, category__is_active=True).count()
    total_orders = Order.objects.count()
    pending_orders = Order.objects.filter(status=Order.Status.PENDING).count()
    cancelled_orders = Order.objects.filter(status=Order.Status.CANCELLED).count()

    revenue_agg = Order.objects.filter(status__in=REVENUE_STATUSES).aggregate(
        total_revenue=Sum("total_amount")
    )
    total_revenue = (revenue_agg["total_revenue"] or Decimal("0.00")).quantize(Decimal("0.01"))

    low_stock_count = StockItem.objects.filter(
        product__is_active=True,
        quantity_on_hand__lte=F("quantity_reserved") + F("low_stock_threshold"),
    ).count()

    recent_orders = list(
        Order.objects.select_related("user")
        .values("id", "order_number", "user__username", "status", "total_amount", "created_at")[:10]
    )
    recent_payments = list(
        Payment.objects.select_related("order", "user")
        .values(
            "id",
            "transaction_reference",
            "order__order_number",
            "user__username",
            "amount",
            "status",
            "created_at",
        )[:10]
    )

    return {
        "total_customers": total_customers,
        "active_products": active_products,
        "total_orders": total_orders,
        "pending_orders": pending_orders,
        "cancelled_orders": cancelled_orders,
        "total_revenue": total_revenue,
        "low_stock_products": low_stock_count,
        "recent_orders": recent_orders,
        "recent_payments": recent_payments,
    }


def get_reports_data() -> dict:
    """Aggregate daily sales, monthly revenue, best sellers, top categories, status & customer spend."""
    paid_orders = Order.objects.filter(status__in=REVENUE_STATUSES)

    daily_sales = list(
        paid_orders.annotate(day=TruncDay("created_at"))
        .values("day")
        .annotate(order_count=Sum(1), revenue=Sum("total_amount"))
        .order_by("-day")[:30]
    )

    monthly_revenue = list(
        paid_orders.annotate(month=TruncMonth("created_at"))
        .values("month")
        .annotate(order_count=Sum(1), revenue=Sum("total_amount"))
        .order_by("-month")[:12]
    )

    best_selling_products = list(
        OrderItem.objects.filter(order__status__in=REVENUE_STATUSES)
        .values("product_sku_snapshot", "product_name_snapshot")
        .annotate(units_sold=Sum("quantity"), sales_amount=Sum("line_total"))
        .order_by("-units_sold")[:10]
    )

    top_categories = list(
        OrderItem.objects.filter(
            order__status__in=REVENUE_STATUSES,
            product__isnull=False,
            product__category__isnull=False,
        )
        .values("product__category__id", "product__category__name")
        .annotate(units_sold=Sum("quantity"), sales_amount=Sum("line_total"))
        .order_by("-sales_amount")[:10]
    )

    status_distribution = list(
        Order.objects.values("status")
        .annotate(count=Sum(1))
        .order_by("status")
    )

    customer_history = list(
        User.objects.filter(role=User.Role.CUSTOMER)
        .annotate(
            order_count=Sum(1, filter=Q(orders__isnull=False)),
            total_spent=Sum("orders__total_amount", filter=Q(orders__status__in=REVENUE_STATUSES)),
        )
        .values("id", "username", "email", "order_count", "total_spent")
        .order_by("-total_spent")[:20]
    )

    return {
        "daily_sales": daily_sales,
        "monthly_revenue": monthly_revenue,
        "best_selling_products": best_selling_products,
        "top_categories": top_categories,
        "status_distribution": status_distribution,
        "customer_purchase_history": customer_history,
    }


def build_orders_csv(queryset) -> str:
    """Serialize an Order queryset into CSV text for admin reporting."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "order_number",
            "username",
            "status",
            "coupon_code",
            "subtotal_amount",
            "discount_amount",
            "total_amount",
            "shipping_city",
            "created_at",
        ]
    )
    for order in queryset.select_related("user"):
        writer.writerow(
            [
                order.order_number,
                order.user.username,
                order.status,
                order.coupon_code,
                str(order.subtotal_amount),
                str(order.discount_amount),
                str(order.total_amount),
                order.shipping_city,
                order.created_at.isoformat(),
            ]
        )
    return buffer.getvalue()