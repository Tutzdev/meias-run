from collections.abc import Mapping
from datetime import datetime
from functools import partial
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from apps.orders.models import Order
from apps.orders.services import stock
from apps.orders.services.notifications import notify_payment_approved

Status = Order.Status

TRANSITIONS: Mapping[str, frozenset[str]] = {
    Status.AWAITING_PAYMENT: frozenset({Status.PAID, Status.CANCELLED, Status.EXPIRED}),
    Status.PLACED: frozenset({Status.PAID, Status.DELIVERED, Status.CANCELLED, Status.EXPIRED}),
    Status.PAID: frozenset({Status.DELIVERED, Status.CANCELLED}),
    Status.CANCELLED: frozenset({Status.PAID}),
    Status.EXPIRED: frozenset({Status.PAID}),
    Status.DELIVERED: frozenset(),
}
FINISHED_STATUSES = (Status.DELIVERED, Status.CANCELLED, Status.EXPIRED)
ANONYMOUS_NAME = "Cliente removido"
ATTENTION_REASON_LENGTH = Order._meta.get_field("attention_reason").max_length

PAID_WITHOUT_STOCK = "O pagamento chegou depois do prazo e as meias já tinham acabado. Combine a troca ou a devolução."
PAID_AFTER_CANCELLATION = "O pagamento chegou depois do cancelamento. As meias foram separadas de novo."


class InvalidTransition(Exception):
    pass


def can_transition(order: Order, target: str) -> bool:
    return target in TRANSITIONS[order.status]


def is_payable(order: Order, now: datetime) -> bool:
    return order.status == Status.AWAITING_PAYMENT and not is_overdue(order, now)


def is_overdue(order: Order, now: datetime) -> bool:
    return order.status in Order.HOLDING_STATUSES and order.reserved_until is not None and order.reserved_until <= now


def holds_stock(order: Order) -> bool:
    # Um pedido pago só mantém reserved_until quando foi pago sem estoque.
    return order.status in Order.HOLDING_STATUSES or (order.status == Status.PAID and order.reserved_until is None)


@transaction.atomic
def mark_paid(order_id: UUID, now: datetime) -> Order:
    order = _lock(order_id)

    if order.paid_at is not None:
        return order

    _require_transition(order, Status.PAID)

    if order.status == Status.CANCELLED:
        _flag(order, PAID_AFTER_CANCELLATION)

    if order.status in Order.HOLDING_STATUSES or _retake_stock(order):
        order.reserved_until = None
    else:
        order.reserved_until = order.reserved_until or now
        _flag(order, PAID_WITHOUT_STOCK)

    order.status = Status.PAID
    order.paid_at = now
    order.save()

    if order.payment_method == Order.PaymentMethod.ONLINE:
        transaction.on_commit(partial(notify_payment_approved, order.id))

    return order


@transaction.atomic
def confirm_arrangement(order_id: UUID, now: datetime) -> Order:
    order = _lock(order_id)

    if order.status != Status.PLACED:
        raise InvalidTransition(f"{order.status} cannot be confirmed")

    order.reserved_until = None
    order.save()
    return order


@transaction.atomic
def mark_delivered(order_id: UUID, now: datetime) -> Order:
    order = _lock(order_id)
    _require_transition(order, Status.DELIVERED)

    order.status = Status.DELIVERED
    order.delivered_at = now
    order.paid_at = order.paid_at or now
    order.needs_attention = False
    order.save()
    return order


@transaction.atomic
def cancel(order_id: UUID, now: datetime) -> Order:
    order = _lock(order_id)
    _require_transition(order, Status.CANCELLED)
    _release(order, Status.CANCELLED)
    return order


@transaction.atomic
def anonymize(order_id: UUID, now: datetime) -> Order:
    order = _lock(order_id)

    if order.status not in FINISHED_STATUSES:
        raise InvalidTransition(f"{order.status} is still open")

    order.customer_name = ANONYMOUS_NAME
    order.customer_phone = ""
    order.location_note = ""
    order.customer_note = ""
    order.meeting_point = None
    order.save()
    return order


def flag_attention(order_id: UUID, reason: str) -> None:
    Order.objects.filter(id=order_id).update(
        needs_attention=True,
        attention_reason=reason[:ATTENTION_REASON_LENGTH],
        updated_at=timezone.now(),
    )


def expire_overdue(now: datetime) -> int:
    overdue = Order.objects.filter(status__in=Order.HOLDING_STATUSES, reserved_until__lte=now)
    order_ids = list(overdue.order_by("reserved_until").values_list("id", flat=True))

    return sum(_expire(order_id, now) for order_id in order_ids)


@transaction.atomic
def _expire(order_id: UUID, now: datetime) -> bool:
    order = _lock(order_id)

    if not is_overdue(order, now):
        return False

    _release(order, Status.EXPIRED)
    return True


def _lock(order_id: UUID) -> Order:
    return Order.objects.select_for_update().get(id=order_id)


def _require_transition(order: Order, target: str) -> None:
    if not can_transition(order, target):
        raise InvalidTransition(f"{order.status} -> {target}")


def _flag(order: Order, reason: str) -> None:
    order.needs_attention = True
    order.attention_reason = reason


def _release(order: Order, target: str) -> None:
    if holds_stock(order):
        stock.put_back(_stock_moves(order))

    order.status = target
    order.save()


def _retake_stock(order: Order) -> bool:
    if any(item.variant_id is None for item in order.items.all()):
        return False

    with transaction.atomic():
        short_ids = stock.take(_stock_moves(order))
        transaction.set_rollback(bool(short_ids))

    return not short_ids


def _stock_moves(order: Order) -> list[stock.StockMove]:
    return [
        stock.StockMove(item.variant_id, item.quantity) for item in order.items.all() if item.variant_id is not None
    ]
