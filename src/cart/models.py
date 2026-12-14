"""Shopping cart and coupon models."""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Coupon(models.Model):
    """Discount coupon with date window, usage limit, and minimum order value."""

    class DiscountType(models.TextChoices):
        PERCENT = "PERCENT", "Percentage"
        FIXED = "FIXED", "Fixed Amount"

    code = models.CharField(max_length=40, unique=True)
    discount_type = models.CharField(max_length=16, choices=DiscountType.choices)
    discount_value = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    min_order_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    max_uses = models.PositiveIntegerField(null=True, blank=True)
    used_count = models.PositiveIntegerField(default=0)
    valid_from = models.DateTimeField()
    valid_until = models.DateTimeField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=Q(discount_value__gt=Decimal("0.00")),
                name="coupon_discount_positive",
            ),
            models.CheckConstraint(
                condition=Q(min_order_amount__gte=Decimal("0.00")),
                name="coupon_min_order_non_negative",
            ),
        ]

    def is_valid_now(self, subtotal: Decimal) -> tuple[bool, str]:
        """Validate active status, time window, usage cap, and minimum order value."""
        now = timezone.now()
        if not self.is_active:
            return False, "Coupon is inactive."
        if now < self.valid_from or now > self.valid_until:
            return False, "Coupon is outside its valid date window."
        if self.max_uses is not None and self.used_count >= self.max_uses:
            return False, "Coupon usage limit reached."
        if subtotal < self.min_order_amount:
            return False, f"Order subtotal must be at least {self.min_order_amount}."
        return True, ""

    def compute_discount(self, subtotal: Decimal) -> Decimal:
        """Calculate discount amount server-side without exceeding subtotal."""
        ok, _ = self.is_valid_now(subtotal)
        if not ok or subtotal <= Decimal("0.00"):
            return Decimal("0.00")
        if self.discount_type == self.DiscountType.PERCENT:
            raw = (subtotal * self.discount_value) / Decimal("100.00")
        else:
            raw = self.discount_value
        return min(raw.quantize(Decimal("0.01")), subtotal)

    def __str__(self) -> str:
        return self.code


class Cart(models.Model):
    """Per-user active shopping cart with optional coupon."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="cart",
    )
    coupon = models.ForeignKey(
        Coupon,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="carts",
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Cart({self.user.username})"


class CartItem(models.Model):
    """Individual product line inside a user's cart."""

    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE, related_name="cart_items")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("cart", "product")]
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.product.sku} x {self.quantity}"
