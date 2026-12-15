"""Server-side cart and coupon calculation/validation service."""
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction

from catalog.models import Product
from .models import Cart, CartItem, Coupon


class CartValidationError(Exception):
    """Raised when a cart operation or coupon violates business rules."""


@dataclass
class CartSummary:
    """Server-computed breakdown of cart items, discounts, and total."""

    items: list[dict]
    subtotal: Decimal
    discount: Decimal
    total: Decimal
    coupon_code: str | None
    coupon_message: str


def get_or_create_cart(user) -> Cart:
    """Retrieve or initialize a single active cart for the user."""
    cart, _ = Cart.objects.get_or_create(user=user)
    return cart


@transaction.atomic
def add_or_update_cart_item(*, user, product_id: int, quantity: int) -> CartItem:
    """Add a product to the cart or update its quantity after validating product & stock."""
    if quantity < 0:
        raise CartValidationError("Quantity cannot be negative.")

    cart = get_or_create_cart(user)
    product = (
        Product.objects.select_related("stock_item")
        .filter(id=product_id, is_active=True, category__is_active=True)
        .first()
    )
    if not product:
        raise CartValidationError("Product is unavailable or inactive.")

    existing = CartItem.objects.filter(cart=cart, product=product).first()
    if quantity == 0:
        if existing:
            existing.delete()
        return existing

    stock_item = getattr(product, "stock_item", None)
    available = stock_item.available_quantity if stock_item else 0
    if quantity > available:
        raise CartValidationError(
            f"Requested quantity ({quantity}) exceeds available stock ({available})."
        )

    if existing:
        existing.quantity = quantity
        existing.save(update_fields=["quantity"])
        return existing

    return CartItem.objects.create(cart=cart, product=product, quantity=quantity)


def compute_cart_summary(cart: Cart) -> CartSummary:
    """Recalculate all line totals, subtotal, coupon discount, and final total on the server."""
    cart_items = list(
        CartItem.objects.select_related("product", "product__stock_item")
        .filter(cart=cart)
        .order_by("id")
    )

    lines: list[dict] = []
    subtotal = Decimal("0.00")

    for item in cart_items:
        unit_price = item.product.price
        line_total = (unit_price * item.quantity).quantize(Decimal("0.01"))
        subtotal += line_total
        avail = item.product.stock_item.available_quantity if hasattr(item.product, "stock_item") else 0
        lines.append(
            {
                "id": item.id,
                "product_id": item.product_id,
                "sku": item.product.sku,
                "name": item.product.name,
                "is_active": item.product.is_active,
                "available_stock": avail,
                "quantity": item.quantity,
                "unit_price": unit_price,
                "line_total": line_total,
            }
        )

    subtotal = subtotal.quantize(Decimal("0.01"))
    discount = Decimal("0.00")
    coupon_code: str | None = None
    coupon_message = ""

    if cart.coupon:
        coupon = cart.coupon
        valid, reason = coupon.is_valid_now(subtotal)
        if valid:
            discount = coupon.compute_discount(subtotal)
            coupon_code = coupon.code
        else:
            coupon_message = reason

    total = max(subtotal - discount, Decimal("0.00")).quantize(Decimal("0.01"))
    return CartSummary(
        items=lines,
        subtotal=subtotal,
        discount=discount,
        total=total,
        coupon_code=coupon_code,
        coupon_message=coupon_message,
    )