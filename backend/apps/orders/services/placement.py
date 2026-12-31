from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from functools import partial
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.models import Q

from apps.cart.services.cart import CartLine
from apps.catalog.models import Variant
from apps.orders.models import Order, OrderItem
from apps.orders.services import stock
from apps.orders.services.notifications import notify_new_order
from apps.store.legal import TERMS_VERSION
from apps.store.models import MeetingPoint, StoreSettings


@dataclass(frozen=True)
class CheckoutData:
    checkout_key: UUID
    customer_name: str
    customer_phone: str
    fulfillment: str
    payment_method: str
    meeting_point: MeetingPoint | None
    location_note: str
    customer_note: str


@dataclass(frozen=True)
class Shortage:
    variant: Variant
    wanted: int
    left: int


class OutOfStock(Exception):
    def __init__(self, lines: Sequence[Shortage]) -> None:
        super().__init__(f"{len(lines)} items without enough stock")
        self.lines = tuple(lines)


class EmptyCart(Exception):
    pass


class StoreClosed(Exception):
    pass


class TotalChanged(Exception):
    pass


class TooManyOpenOrders(Exception):
    pass


def place_order(
    data: CheckoutData,
    lines: Sequence[CartLine],
    now: datetime,
    *,
    allow_closed: bool = False,
    expected_total: Decimal | None = None,
) -> Order:
    placed = _find_placed(data.checkout_key)

    if placed:
        return placed

    if not allow_closed and not StoreSettings.load().accepting_orders:
        raise StoreClosed

    if not lines:
        raise EmptyCart

    try:
        return _place(data, lines, now, expected_total)
    except IntegrityError:
        # A mesma checkout_key pode ter sido gravada por outra requisição nesse intervalo.
        placed = _find_placed(data.checkout_key)

        if placed is None:
            raise

        return placed


@transaction.atomic
def _place(
    data: CheckoutData,
    lines: Sequence[CartLine],
    now: datetime,
    expected_total: Decimal | None,
) -> Order:
    _lock_phone(data.customer_phone)
    placed = _find_placed(data.checkout_key)

    if placed:
        return placed

    _require_open_order_quota(data.customer_phone, now)
    items = _build_items(lines)
    total = sum((item.subtotal for item in items), Decimal("0.00"))

    if expected_total is not None and expected_total != total:
        raise TotalChanged

    order = _create_order(data, total, now)
    _take_stock(lines)
    _save_items(order, items)

    if order.payment_method == Order.PaymentMethod.ARRANGED:
        transaction.on_commit(partial(notify_new_order, order.id))

    return order


def _find_placed(checkout_key: UUID) -> Order | None:
    return Order.objects.filter(checkout_key=checkout_key).first()


def _lock_phone(phone: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [int(phone)])


def _require_open_order_quota(phone: str, now: datetime) -> None:
    unpaid = Order.objects.filter(
        ~Q(reserved_until__lte=now),
        customer_phone=phone,
        status__in=Order.HOLDING_STATUSES,
    ).count()

    if unpaid >= settings.ORDER_MAX_OPEN_PER_PHONE:
        raise TooManyOpenOrders


def _build_items(lines: Sequence[CartLine]) -> list[OrderItem]:
    variants = _load_variants(line.variant.id for line in lines)
    hidden = [Shortage(line.variant, line.quantity, 0) for line in lines if line.variant.id not in variants]

    if hidden:
        raise OutOfStock(hidden)

    return [_snapshot(variants[line.variant.id], line.quantity) for line in lines]


def _snapshot(variant: Variant, quantity: int) -> OrderItem:
    return OrderItem(
        variant=variant,
        product_name=variant.colorway.product.name,
        color_name=variant.colorway.name,
        size=variant.size,
        unit_price=variant.colorway.product.price,
        quantity=quantity,
    )


def _create_order(data: CheckoutData, total: Decimal, now: datetime) -> Order:
    is_online = data.payment_method == Order.PaymentMethod.ONLINE

    return Order.objects.create(
        checkout_key=data.checkout_key,
        status=Order.Status.AWAITING_PAYMENT if is_online else Order.Status.PLACED,
        fulfillment=data.fulfillment,
        payment_method=data.payment_method,
        customer_name=data.customer_name,
        customer_phone=data.customer_phone,
        meeting_point=data.meeting_point,
        location_note=data.location_note,
        customer_note=data.customer_note,
        total=total,
        terms_version=TERMS_VERSION,
        terms_accepted_at=now,
        reserved_until=now + (settings.ORDER_ONLINE_HOLD if is_online else settings.ORDER_ARRANGED_HOLD),
    )


def _take_stock(lines: Sequence[CartLine]) -> None:
    short_ids = stock.take(stock.StockMove(line.variant.id, line.quantity) for line in lines)

    if not short_ids:
        return

    left = dict(Variant.objects.filter(id__in=short_ids).values_list("id", "stock"))
    raise OutOfStock(
        [
            Shortage(line.variant, line.quantity, left.get(line.variant.id, 0))
            for line in lines
            if line.variant.id in short_ids
        ]
    )


def _save_items(order: Order, items: Sequence[OrderItem]) -> None:
    for item in items:
        item.order = order

    OrderItem.objects.bulk_create(items)


def _load_variants(variant_ids: Iterable[int]) -> dict[int, Variant]:
    return (
        Variant.objects.filter(colorway__product__is_active=True)
        .select_related("colorway__product")
        .in_bulk(list(variant_ids))
    )
