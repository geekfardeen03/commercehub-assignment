"""Atomic inventory operations with PostgreSQL row locking."""
from django.db import transaction
from django.utils.translation import gettext_lazy as _


class InsufficientStockError(Exception):
    """Raised when available stock cannot satisfy a requested reservation."""


class InvalidStockAdjustmentError(Exception):
    """Raised when an adjustment would violate stock invariants."""


def _log_movement(
    *,
    stock_item,
    reason: str,
    on_hand_delta: int,
    reserved_delta: int,
    actor=None,
    reference: str = "",
    note: str = "",
):
    """Create an immutable StockMovement entry reflecting post-update balances."""
    from .models import StockMovement

    return StockMovement.objects.create(
        stock_item=stock_item,
        actor=actor,
        reason=reason,
        on_hand_delta=on_hand_delta,
        reserved_delta=reserved_delta,
        on_hand_after=stock_item.quantity_on_hand,
        reserved_after=stock_item.quantity_reserved,
        reference=reference,
        note=note,
    )


@transaction.atomic
def reserve_stock(*, product_id: int, quantity: int, actor=None, reference: str = "", note: str = ""):
    """Atomically lock and reserve available stock for a product."""
    from .models import StockItem

    if quantity <= 0:
        raise InvalidStockAdjustmentError(_("Reservation quantity must be positive."))

    stock_item = (
        StockItem.objects.select_for_update()
        .select_related("product")
        .filter(product_id=product_id, product__is_active=True)
        .first()
    )
    if not stock_item:
        raise InsufficientStockError(_("Product is inactive or has no inventory record."))

    available = stock_item.quantity_on_hand - stock_item.quantity_reserved
    if available < quantity:
        raise InsufficientStockError(
            _("Only %(avail)s unit(s) available for %(sku)s.")
            % {"avail": available, "sku": stock_item.product.sku}
        )

    stock_item.quantity_reserved += quantity
    stock_item.full_clean()
    stock_item.save(update_fields=["quantity_reserved", "updated_at"])

    _log_movement(
        stock_item=stock_item,
        reason="RESERVATION",
        on_hand_delta=0,
        reserved_delta=quantity,
        actor=actor,
        reference=reference,
        note=note or "Reserved stock during checkout",
    )
    return stock_item


@transaction.atomic
def release_reserved_stock(
    *,
    product_id: int,
    quantity: int,
    reason: str,
    actor=None,
    reference: str = "",
    note: str = "",
):
    """Release reserved units back to available stock without exceeding reserved count."""
    from .models import StockItem

    if quantity <= 0:
        raise InvalidStockAdjustmentError(_("Release quantity must be positive."))

    stock_item = StockItem.objects.select_for_update().get(product_id=product_id)
    if stock_item.quantity_reserved < quantity:
        raise InvalidStockAdjustmentError(_("Cannot release more than currently reserved stock."))

    stock_item.quantity_reserved -= quantity
    stock_item.full_clean()
    stock_item.save(update_fields=["quantity_reserved", "updated_at"])

    _log_movement(
        stock_item=stock_item,
        reason=reason,
        on_hand_delta=0,
        reserved_delta=-quantity,
        actor=actor,
        reference=reference,
        note=note,
    )
    return stock_item


@transaction.atomic
def adjust_on_hand_stock(
    *,
    product_id: int,
    on_hand_delta: int,
    actor=None,
    reason: str = "ADMIN_ADJUSTMENT",
    reference: str = "",
    note: str = "",
):
    """Adjust on-hand stock while keeping quantity_on_hand >= quantity_reserved."""
    from .models import StockItem

    if on_hand_delta == 0:
        raise InvalidStockAdjustmentError(_("Adjustment delta must be non-zero."))

    stock_item = StockItem.objects.select_for_update().get(product_id=product_id)
    new_on_hand = stock_item.quantity_on_hand + on_hand_delta
    if new_on_hand < 0 or new_on_hand < stock_item.quantity_reserved:
        raise InvalidStockAdjustmentError(
            _("New on-hand stock cannot be negative or below currently reserved units.")
        )

    stock_item.quantity_on_hand = new_on_hand
    stock_item.full_clean()
    stock_item.save(update_fields=["quantity_on_hand", "updated_at"])

    _log_movement(
        stock_item=stock_item,
        reason=reason,
        on_hand_delta=on_hand_delta,
        reserved_delta=0,
        actor=actor,
        reference=reference,
        note=note,
    )
    return stock_item
