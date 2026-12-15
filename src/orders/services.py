"""Order creation, snapshot, and state-transition service."""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils.translation import gettext_lazy as _

from accounts.models import Address
from cart.models import Cart, CartItem, Coupon
from cart.services import CartValidationError, compute_cart_summary
from inventory.services import InsufficientStockError, release_reserved_stock, reserve_stock
from .models import Order, OrderItem, OrderStatusHistory


class OrderError(Exception):
    """Raised when an order operation or state transition is invalid."""


def _record_status_history(*, order: Order, from_status: str, to_status: str, actor=None, reason: str = "") -> None:
    OrderStatusHistory.objects.create(
        order=order,
        from_status=from_status,
        to_status=to_status,
        changed_by=actor,
        reason=reason or f"Status changed from {from_status or 'NEW'} to {to_status}",
    )


def _snapshot_address(address: Address, prefix: str) -> dict[str, str]:
    return {
        f"{prefix}_full_name": address.full_name,
        f"{prefix}_phone": address.phone,
        f"{prefix}_line1": address.line1,
        f"{prefix}_line2": address.line2,
        f"{prefix}_city": address.city,
        f"{prefix}_state": address.state,
        f"{prefix}_postal_code": address.postal_code,
        f"{prefix}_country": address.country,
    }


@transaction.atomic
def create_order_from_cart(
    *,
    user,
    shipping_address_id: int,
    billing_address_id: int | None = None,
    idempotency_key: str | None = None,
) -> tuple[Order, bool]:
    """Create an Order from user's cart atomically.

    Returns (order, created). If idempotency_key matches an existing order
    for the same user, returns that order without re-charging or re-reserving.
    """
    if idempotency_key:
        existing_order = Order.objects.filter(idempotency_key=idempotency_key).first()
        if existing_order:
            if existing_order.user_id != user.id:
                raise OrderError(_("Idempotency key already belongs to another account."))
            return existing_order, False

    cart = (
        Cart.objects.select_related("coupon")
        .filter(user=user)
        .first()
    )
    if not cart:
        raise OrderError(_("Cart is empty."))

    cart_items = list(
        CartItem.objects.select_related("product", "product__category")
        .filter(cart=cart)
        .order_by("id")
    )
    if not cart_items:
        raise OrderError(_("Cart is empty."))

    shipping_addr = Address.objects.filter(id=shipping_address_id, user=user).first()
    if not shipping_addr:
        raise OrderError(_("Valid shipping address is required."))

    if billing_address_id is not None:
        billing_addr = Address.objects.filter(id=billing_address_id, user=user).first()
        if not billing_addr:
            raise OrderError(_("Valid billing address is required."))
    else:
        billing_addr = shipping_addr

    # Revalidate active products and calculate totals strictly on the server
    for item in cart_items:
        if not item.product.is_active or not item.product.category.is_active:
            raise OrderError(_("Product '%(name)s' is no longer available.") % {"name": item.product.name})

    summary = compute_cart_summary(cart)
    if summary.items and len(summary.items) != len(cart_items):
        raise OrderError(_("Cart items changed during checkout; please review your cart."))

    applied_coupon: Coupon | None = None
    if cart.coupon_id:
        coupon_locked = Coupon.objects.select_for_update().filter(id=cart.coupon_id).first()
        if coupon_locked:
            ok, reason = coupon_locked.is_valid_now(summary.subtotal)
            if not ok:
                raise CartValidationError(reason)
            applied_coupon = coupon_locked

    order_kwargs = {
        "user": user,
        "status": Order.Status.PENDING,
        "idempotency_key": idempotency_key,
        "coupon_code": applied_coupon.code if applied_coupon else "",
        "subtotal_amount": summary.subtotal,
        "discount_amount": summary.discount,
        "total_amount": summary.total,
        **_snapshot_address(shipping_addr, "shipping"),
        **_snapshot_address(billing_addr, "billing"),
    }

    try:
        order = Order.objects.create(**order_kwargs)
    except IntegrityError as exc:
        if idempotency_key:
            existing = Order.objects.filter(idempotency_key=idempotency_key, user=user).first()
            if existing:
                return existing, False
        raise OrderError(_("Could not create order due to a conflict.")) from exc

    # Reserve stock with row locks; any failure rolls back the entire transaction
    for item in cart_items:
        try:
            reserve_stock(
                product_id=item.product_id,
                quantity=item.quantity,
                actor=user,
                reference=order.order_number,
                note=f"Reserved for order {order.order_number}",
            )
        except InsufficientStockError as exc:
            raise OrderError(str(exc)) from exc

        unit_price = item.product.price
        line_total = (unit_price * item.quantity).quantize(Decimal("0.01"))
        OrderItem.objects.create(
            order=order,
            product=item.product,
            product_name_snapshot=item.product.name,
            product_sku_snapshot=item.product.sku,
            unit_price_snapshot=unit_price,
            quantity=item.quantity,
            line_total=line_total,
        )

    if applied_coupon:
        applied_coupon.used_count += 1
        applied_coupon.save(update_fields=["used_count"])

    _record_status_history(
        order=order,
        from_status="",
        to_status=Order.Status.PENDING,
        actor=user,
        reason="Order created from cart; stock reserved",
    )

    # Clear cart items and applied coupon after order creation
    CartItem.objects.filter(cart=cart).delete()
    if cart.coupon_id:
        cart.coupon = None
        cart.save(update_fields=["coupon", "updated_at"])

    return order, True


@transaction.atomic
def transition_order_status(
    *,
    order_id: int,
    next_status: str,
    actor,
    reason: str = "",
    is_customer_request: bool = False,
) -> Order:
    """Validate and apply an order status change, releasing stock when eligible."""
    order = Order.objects.select_for_update().prefetch_related("items").filter(id=order_id).first()
    if not order:
        raise OrderError(_("Order not found."))

    if is_customer_request:
        if next_status != Order.Status.CANCELLED:
            raise OrderError(_("Customers can only request order cancellation."))
        if order.status not in {Order.Status.PENDING, Order.Status.PAYMENT_FAILED}:
            raise OrderError(
                _("Order in status '%(status)s' cannot be cancelled by customer.")
                % {"status": order.status}
            )

    if not order.can_transition_to(next_status):
        raise OrderError(
            _("Invalid transition from '%(curr)s' to '%(next)s'.")
            % {"curr": order.status, "next": next_status}
        )

    prev_status = order.status

    # Release reserved stock once when cancelling an unconfirmed/pending/failed order
    if next_status == Order.Status.CANCELLED and prev_status in {
        Order.Status.PENDING,
        Order.Status.PAYMENT_FAILED,
    }:
        for item in order.items.all():
            if item.product_id:
                release_reserved_stock(
                    product_id=item.product_id,
                    quantity=item.quantity,
                    reason="RELEASE_CANCELLED",
                    actor=actor,
                    reference=order.order_number,
                    note=reason or f"Order {order.order_number} cancelled",
                )

    order.status = next_status
    order.save(update_fields=["status", "updated_at"])

    _record_status_history(
        order=order,
        from_status=prev_status,
        to_status=next_status,
        actor=actor,
        reason=reason or f"Transitioned from {prev_status} to {next_status}",
    )
    return order