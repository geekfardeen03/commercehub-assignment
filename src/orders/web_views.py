"""Server-rendered customer storefront and admin dashboard views."""
import uuid

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.models import Address
from accounts.serializers import (
    AddressSerializer,
    ChangePasswordSerializer,
    RegisterSerializer,
    UserProfileSerializer,
)
from analytics.services import build_orders_csv, get_dashboard_summary, get_reports_data
from cart.models import Cart, CartItem, Coupon
from cart.services import CartValidationError, add_or_update_cart_item, compute_cart_summary, get_or_create_cart
from catalog.models import Category, Product
from inventory.models import StockItem, StockMovement
from inventory.services import InvalidStockAdjustmentError, adjust_on_hand_stock
from payments.services import PaymentError, initiate_payment
from .models import Order
from .services import OrderError, create_order_from_cart, transition_order_status


def _is_admin(user) -> bool:
    return bool(user.is_authenticated and getattr(user, "is_admin_staff", False))


def _serializer_errors(serializer) -> str:
    return " ".join(
        str(error)
        for field_errors in serializer.errors.values()
        for error in field_errors
    )


def login_page(request):
    """Simple session login page for customer and admin browser flows."""
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=username, password=password)
        if user and user.is_active:
            login(request, user)
            next_url = request.POST.get("next") or request.GET.get("next") or "/"
            if not url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                next_url = "/"
            return redirect(next_url)
        messages.error(request, "Invalid credentials or inactive account.")
    return render(request, "web/login.html", {"next": request.GET.get("next", "/")})


def register_page(request):
    """Create a customer account and sign in after successful registration."""
    if request.user.is_authenticated:
        return redirect("web-storefront")

    form_data = {
        field: request.POST.get(field, "")
        for field in ("username", "email", "first_name", "last_name", "phone")
    }

    if request.method == "POST":
        serializer = RegisterSerializer(data=request.POST)
        if serializer.is_valid():
            user = serializer.save()
            login(request, user)
            messages.success(request, "Your account is ready.")
            return redirect("web-storefront")
        messages.error(request, _serializer_errors(serializer))

    return render(request, "web/register.html", {"form_data": form_data})


@require_POST
def logout_page(request):
    """Log out current session user."""
    logout(request)
    return redirect("web-storefront")


@login_required(login_url="/login/")
def account_page(request):
    """Manage the signed-in customer's profile and saved addresses."""
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action == "update_profile":
            serializer = UserProfileSerializer(
                request.user,
                data=request.POST,
                partial=True,
            )
            if serializer.is_valid():
                serializer.save()
                messages.success(request, "Profile updated.")
            else:
                messages.error(request, _serializer_errors(serializer))
        elif action == "add_address":
            serializer = AddressSerializer(data=request.POST)
            if serializer.is_valid():
                serializer.save(user=request.user)
                messages.success(request, "Address saved.")
            else:
                messages.error(request, _serializer_errors(serializer))
        elif action == "change_password":
            serializer = ChangePasswordSerializer(data=request.POST)
            if serializer.is_valid():
                if not request.user.check_password(serializer.validated_data["old_password"]):
                    messages.error(request, "The current password is incorrect.")
                else:
                    request.user.set_password(serializer.validated_data["new_password"])
                    request.user.save(update_fields=["password"])
                    update_session_auth_hash(request, request.user)
                    messages.success(request, "Password updated.")
            else:
                messages.error(request, _serializer_errors(serializer))
        elif action == "remove_address":
            address = get_object_or_404(
                Address,
                id=request.POST.get("address_id"),
                user=request.user,
            )
            address.delete()
            messages.success(request, "Address removed.")
        return redirect("web-account")

    return render(
        request,
        "web/account.html",
        {
            "addresses": Address.objects.filter(user=request.user),
        },
    )


def storefront_page(request):
    """Customer catalog browsing with search, category filter, and cart summary."""
    query = request.GET.get("q", "").strip()
    category_slug = request.GET.get("category", "").strip()

    products = Product.objects.select_related("category", "stock_item").filter(
        is_active=True,
        category__is_active=True,
    )
    if category_slug:
        products = products.filter(category__slug=category_slug)
    if query:
        products = products.filter(Q(name__icontains=query) | Q(sku__icontains=query) | Q(description__icontains=query))

    categories = Category.objects.filter(is_active=True).order_by("name")
    cart_summary = compute_cart_summary(get_or_create_cart(request.user)) if request.user.is_authenticated else None

    return render(
        request,
        "web/storefront.html",
        {
            "products": products.order_by("-created_at"),
            "categories": categories,
            "query": query,
            "selected_category": category_slug,
            "cart_summary": cart_summary,
        },
    )


@login_required(login_url="/login/")
def cart_and_checkout_page(request):
    """Customer cart management, coupon application, address selection, and checkout."""
    cart = get_or_create_cart(request.user)
    addresses = Address.objects.filter(user=request.user)

    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "upsert_item":
                product_id = int(request.POST["product_id"])
                quantity = int(request.POST["quantity"])
                add_or_update_cart_item(user=request.user, product_id=product_id, quantity=quantity)
                messages.success(request, "Cart updated.")
            elif action == "remove_item":
                item = get_object_or_404(CartItem, id=int(request.POST["item_id"]), cart=cart)
                item.delete()
                messages.success(request, "Item removed from cart.")
            elif action == "apply_coupon":
                code = request.POST.get("coupon_code", "").strip().upper()
                coupon = Coupon.objects.filter(code__iexact=code).first()
                if not coupon:
                    messages.error(request, "Invalid coupon code.")
                else:
                    cart.coupon = coupon
                    cart.save(update_fields=["coupon", "updated_at"])
                    messages.success(request, f"Applied coupon {coupon.code}.")
            elif action == "checkout":
                shipping_id = int(request.POST["shipping_address_id"])
                idem_key = request.POST.get("idempotency_key", "").strip() or None
                order, _ = create_order_from_cart(
                    user=request.user,
                    shipping_address_id=shipping_id,
                    idempotency_key=idem_key,
                )
                messages.success(request, f"Order {order.order_number} created.")
                return redirect("web-order-detail", order_id=order.id)
        except (CartValidationError, OrderError, ValueError, KeyError) as exc:
            messages.error(request, str(exc))
        return redirect("web-cart")

    summary = compute_cart_summary(cart)
    return render(
        request,
        "web/cart.html",
        {
            "summary": summary,
            "addresses": addresses,
            "checkout_idempotency_key": uuid.uuid4(),
        },
    )


@login_required(login_url="/login/")
def orders_list_page(request):
    """Customer order history list."""
    qs = Order.objects.prefetch_related("items").order_by("-created_at")
    if not _is_admin(request.user):
        qs = qs.filter(user=request.user)
    return render(request, "web/orders.html", {"orders": qs})


@login_required(login_url="/login/")
def order_detail_page(request, order_id: int):
    """Order detail with simulated payment initiation, cancellation, and status audit log."""
    qs = Order.objects.select_related("user").prefetch_related("items", "status_history", "payments")
    order = get_object_or_404(qs, id=order_id)
    if order.user_id != request.user.id and not _is_admin(request.user):
        return HttpResponseForbidden("You do not have access to this order.")

    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "pay":
                outcome = request.POST.get("outcome", "SUCCEEDED")
                idem_key = request.POST.get("idempotency_key", "").strip() or f"web-pay-{order.id}-{request.user.id}"
                initiate_payment(
                    user=request.user,
                    order_id=order.id,
                    idempotency_key=idem_key,
                    simulate_outcome=outcome,
                )
                messages.success(request, f"Payment processed ({outcome}).")
            elif action == "cancel":
                transition_order_status(
                    order_id=order.id,
                    next_status=Order.Status.CANCELLED,
                    actor=request.user,
                    reason=request.POST.get("reason", "Cancelled by customer"),
                    is_customer_request=not _is_admin(request.user),
                )
                messages.success(request, "Order cancelled.")
        except (PaymentError, OrderError) as exc:
            messages.error(request, str(exc))
        return redirect("web-order-detail", order_id=order.id)

    return render(request, "web/order_detail.html", {"order": order})


@login_required(login_url="/login/")
def admin_dashboard_page(request):
    """Admin dashboard with real DB metrics, order status transitions, and CSV download."""
    if not _is_admin(request.user):
        return HttpResponseForbidden("Admin or Super Admin role required.")

    if request.method == "POST":
        try:
            transition_order_status(
                order_id=int(request.POST["order_id"]),
                next_status=request.POST["next_status"],
                actor=request.user,
                reason=request.POST.get("reason", "Updated via admin dashboard"),
                is_customer_request=False,
            )
            messages.success(request, "Order status updated.")
        except (OrderError, ValueError, KeyError) as exc:
            messages.error(request, str(exc))
        return redirect("web-admin-dashboard")

    summary = get_dashboard_summary()
    reports = get_reports_data()
    orders = Order.objects.select_related("user").order_by("-created_at")[:25]
    return render(
        request,
        "web/admin_dashboard.html",
        {
            "summary": summary,
            "reports": reports,
            "orders": orders,
            "statuses": Order.Status.values,
        },
    )


@login_required(login_url="/login/")
def admin_inventory_page(request):
    """Provide an audited stock adjustment flow for store admins."""
    if not _is_admin(request.user):
        return HttpResponseForbidden("Admin or Super Admin role required.")

    if request.method == "POST":
        try:
            product_id = int(request.POST["product_id"])
            quantity_delta = int(request.POST["quantity_delta"])
            note = request.POST.get("note", "").strip()
            with transaction.atomic():
                product = Product.objects.filter(
                    id=product_id,
                    is_active=True,
                    category__is_active=True,
                ).first()
                if not product:
                    raise ValueError("Choose an active product.")
                if quantity_delta <= 0 and not StockItem.objects.filter(product=product).exists():
                    raise InvalidStockAdjustmentError("Add stock before recording a stock removal.")
                StockItem.objects.get_or_create(product=product)
                adjust_on_hand_stock(
                    product_id=product_id,
                    on_hand_delta=quantity_delta,
                    actor=request.user,
                    reason="ADMIN_ADJUSTMENT",
                    note=note,
                )
            messages.success(request, "Inventory adjustment saved to the stock ledger.")
        except (InvalidStockAdjustmentError, StockItem.DoesNotExist, ValueError, KeyError) as exc:
            messages.error(request, str(exc) or "Enter a valid product and quantity adjustment.")
        return redirect("web-admin-inventory")

    return render(
        request,
        "web/inventory.html",
        {
            "products": Product.objects.filter(
                is_active=True,
                category__is_active=True,
            ).order_by("name"),
            "stock_items": StockItem.objects.select_related("product").order_by("product__name"),
            "movements": StockMovement.objects.select_related(
                "stock_item__product",
                "actor",
            )[:20],
        },
    )


@login_required(login_url="/login/")
def admin_export_csv_page(request):
    """Download CSV report of orders for authorized admins."""
    if not _is_admin(request.user):
        return HttpResponseForbidden("Admin or Super Admin role required.")
    csv_text = build_orders_csv(Order.objects.all().order_by("-created_at"))
    response = HttpResponse(csv_text, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="orders_report.csv"'
    return response