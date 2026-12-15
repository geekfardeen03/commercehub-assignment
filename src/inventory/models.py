"""Inventory stock and immutable adjustment ledger models."""
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q


class StockItem(models.Model):
    """Tracks on-hand and reserved quantities per catalog product."""

    product = models.OneToOneField(
        "catalog.Product",
        on_delete=models.CASCADE,
        related_name="stock_item",
    )
    quantity_on_hand = models.PositiveIntegerField(
        default=0,
        validators=[MinValueValidator(0)],
    )
    quantity_reserved = models.PositiveIntegerField(
        default=0,
        validators=[MinValueValidator(0)],
    )
    low_stock_threshold = models.PositiveIntegerField(
        default=5,
        validators=[MinValueValidator(0)],
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["product__sku"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity_on_hand__gte=0),
                name="stock_on_hand_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(quantity_reserved__gte=0),
                name="stock_reserved_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(quantity_reserved__lte=F("quantity_on_hand")),
                name="stock_reserved_lte_on_hand",
            ),
        ]

    @property
    def available_quantity(self) -> int:
        """Units available for new reservations."""
        return max(self.quantity_on_hand - self.quantity_reserved, 0)

    @property
    def is_low_stock(self) -> bool:
        """Return True when available stock is at or below the threshold."""
        return self.available_quantity <= self.low_stock_threshold

    def __str__(self) -> str:
        return (
            f"{self.product.sku}: on_hand={self.quantity_on_hand}, "
            f"reserved={self.quantity_reserved}, avail={self.available_quantity}"
        )


class StockMovement(models.Model):
    """Immutable audit log of every stock change or reservation event."""

    class Reason(models.TextChoices):
        RESTOCK = "RESTOCK", "Restock / Admin Addition"
        ADMIN_ADJUSTMENT = "ADMIN_ADJUSTMENT", "Admin Manual Adjustment"
        RESERVATION = "RESERVATION", "Reserved on Checkout"
        RELEASE_CANCELLED = "RELEASE_CANCELLED", "Released on Order Cancellation"
        RELEASE_FAILED = "RELEASE_FAILED", "Released on Payment Failure"
        RELEASE_EXPIRED = "RELEASE_EXPIRED", "Released on Reservation Expiry"
        COMMITTED_SALE = "COMMITTED_SALE", "Committed on Order Confirmation"

    stock_item = models.ForeignKey(
        StockItem,
        on_delete=models.PROTECT,
        related_name="movements",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    reason = models.CharField(max_length=32, choices=Reason.choices, db_index=True)
    on_hand_delta = models.IntegerField(default=0)
    reserved_delta = models.IntegerField(default=0)
    on_hand_after = models.PositiveIntegerField()
    reserved_after = models.PositiveIntegerField()
    reference = models.CharField(max_length=100, blank=True, db_index=True)
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["stock_item", "-created_at"], name="idx_mov_item_time"),
        ]

    def save(self, *args, **kwargs):
        """Prevent mutating existing ledger records after creation."""
        if self.pk is not None:
            raise ValueError("StockMovement records are immutable and cannot be updated.")
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return (
            f"[{self.reason}] {self.stock_item.product.sku} "
            f"(on_hand={self.on_hand_delta:+d}, reserved={self.reserved_delta:+d})"
        )