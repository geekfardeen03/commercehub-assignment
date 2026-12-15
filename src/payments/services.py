"""Simulated payment initiation and idempotent webhook processing service."""
from django.db import IntegrityError, transaction
from django.utils.translation import gettext_lazy as _

from inventory.services import release_reserved_stock
from orders.models import Order
from orders.services import transition_order_status
from .models import Payment, WebhookEventLog


class PaymentError(Exception):
    """Raised when a payment or webhook operation fails validation."""


@transaction.atomic
def initiate_payment(
    *,
    user,
    order_id: int,
    idempotency_key: str,
    simulate_outcome: str = "SUCCEEDED",
) -> tuple[Payment, bool]:
    """Initiate or return an existing payment attempt using idempotency_key."""
    if not idempotency_key:
        raise PaymentError(_("Idempotency key is required for payment initiation."))

    existing = Payment.objects.select_related("order").filter(idempotency_key=idempotency_key).first()
    if existing:
        if existing.user_id != user.id:
            raise PaymentError(_("Idempotency key already belongs to another user."))
        return existing, False

    order = Order.objects.select_for_update().filter(id=order_id).first()
    if not order:
        raise PaymentError(_("Order not found."))
    if order.user_id != user.id and not getattr(user, "is_admin_staff", False):
        raise PaymentError(_("You do not have permission to pay for this order."))
    if order.status not in {Order.Status.PENDING, Order.Status.PAYMENT_FAILED}:
        raise PaymentError(_("Order cannot be paid in status '%(status)s'.") % {"status": order.status})

    outcome = simulate_outcome.upper()
    if outcome not in {Payment.Status.SUCCEEDED, Payment.Status.FAILED}:
        raise PaymentError(_("Simulated outcome must be SUCCEEDED or FAILED."))

    try:
        payment = Payment.objects.create(
            order=order,
            user=user,
            idempotency_key=idempotency_key,
            amount=order.total_amount,
            status=Payment.Status.INITIATED,
        )
    except IntegrityError as exc:
        dup = Payment.objects.filter(idempotency_key=idempotency_key).first()
        if dup:
            return dup, False
        raise PaymentError(_("Duplicate payment conflict.")) from exc

    return apply_payment_outcome(
        transaction_reference=payment.transaction_reference,
        outcome=outcome,
        actor=user,
        reason=f"Simulated gateway outcome: {outcome}",
    ), True


@transaction.atomic
def apply_payment_outcome(
    *,
    transaction_reference: str,
    outcome: str,
    actor=None,
    reason: str = "",
) -> Payment:
    """Apply a payment state transition and synchronize order/stock state safely."""
    payment = (
        Payment.objects.select_for_update()
        .select_related("order")
        .prefetch_related("order__items")
        .filter(transaction_reference=transaction_reference)
        .first()
    )
    if not payment:
        raise PaymentError(_("Payment transaction not found."))

    normalized = outcome.upper()
    order = payment.order

    # Already in target state -> safe no-op
    if payment.status == normalized:
        return payment

    if payment.status in {Payment.Status.SUCCEEDED, Payment.Status.REFUNDED}:
        raise PaymentError(_("Completed/refunded payment cannot change to '%(status)s'.") % {"status": normalized})

    if normalized == Payment.Status.SUCCEEDED:
        payment.status = Payment.Status.SUCCEEDED
        payment.save(update_fields=["status", "updated_at"])
        if order.status == Order.Status.PENDING:
            transition_order_status(
                order_id=order.id,
                next_status=Order.Status.CONFIRMED,
                actor=actor,
                reason=reason or f"Payment {payment.transaction_reference} succeeded",
            )
    elif normalized == Payment.Status.FAILED:
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=["status", "updated_at"])
        if order.status == Order.Status.PENDING:
            transition_order_status(
                order_id=order.id,
                next_status=Order.Status.PAYMENT_FAILED,
                actor=actor,
                reason=reason or f"Payment {payment.transaction_reference} failed",
            )
            for item in order.items.all():
                if item.product_id:
                    release_reserved_stock(
                        product_id=item.product_id,
                        quantity=item.quantity,
                        reason="RELEASE_FAILED",
                        actor=actor,
                        reference=order.order_number,
                        note=f"Released after payment failure {payment.transaction_reference}",
                    )
    elif normalized == Payment.Status.REFUNDED:
        raise PaymentError(_("Use refund_payment() to refund a succeeded payment."))
    else:
        raise PaymentError(_("Unsupported payment outcome '%(outcome)s'.") % {"outcome": outcome})

    return payment


@transaction.atomic
def refund_payment(*, transaction_reference: str, actor, reason: str = "") -> Payment:
    """Refund a succeeded payment and mark order as REFUNDED."""
    payment = Payment.objects.select_for_update().select_related("order").filter(
        transaction_reference=transaction_reference
    ).first()
    if not payment:
        raise PaymentError(_("Payment transaction not found."))
    if payment.status == Payment.Status.REFUNDED:
        return payment
    if payment.status != Payment.Status.SUCCEEDED:
        raise PaymentError(_("Only SUCCEEDED payments can be refunded."))

    payment.status = Payment.Status.REFUNDED
    payment.save(update_fields=["status", "updated_at"])

    if payment.order.can_transition_to(Order.Status.REFUNDED):
        transition_order_status(
            order_id=payment.order_id,
            next_status=Order.Status.REFUNDED,
            actor=actor,
            reason=reason or f"Refunded payment {payment.transaction_reference}",
        )
    return payment


@transaction.atomic
def process_payment_webhook(*, event_id: str, event_type: str, transaction_reference: str, payload: dict | None = None) -> dict:
    """Idempotently process a payment webhook callback by event_id."""
    if not event_id or not transaction_reference:
        raise PaymentError(_("event_id and transaction_reference are required."))

    existing_event = WebhookEventLog.objects.filter(event_id=event_id).first()
    if existing_event:
        return {
            "status": "duplicate_ignored",
            "event_id": event_id,
            "transaction_reference": existing_event.transaction_reference,
        }

    try:
        WebhookEventLog.objects.create(
            event_id=event_id,
            event_type=event_type,
            transaction_reference=transaction_reference,
            payload=payload or {},
        )
    except IntegrityError:
        return {
            "status": "duplicate_ignored",
            "event_id": event_id,
            "transaction_reference": transaction_reference,
        }

    event_upper = event_type.upper()
    if event_upper in {"PAYMENT.SUCCEEDED", "SUCCEEDED", "PAYMENT_CAPTURED"}:
        payment = apply_payment_outcome(
            transaction_reference=transaction_reference,
            outcome=Payment.Status.SUCCEEDED,
            reason=f"Webhook {event_id} ({event_type})",
        )
    elif event_upper in {"PAYMENT.FAILED", "FAILED", "PAYMENT_FAILED"}:
        payment = apply_payment_outcome(
            transaction_reference=transaction_reference,
            outcome=Payment.Status.FAILED,
            reason=f"Webhook {event_id} ({event_type})",
        )
    elif event_upper in {"PAYMENT.REFUNDED", "REFUNDED"}:
        payment = refund_payment(
            transaction_reference=transaction_reference,
            actor=None,
            reason=f"Webhook {event_id} ({event_type})",
        )
    else:
        raise PaymentError(_("Unsupported webhook event_type '%(etype)s'.") % {"etype": event_type})

    return {
        "status": "processed",
        "event_id": event_id,
        "transaction_reference": payment.transaction_reference,
        "payment_status": payment.status,
        "order_status": payment.order.status,
    }