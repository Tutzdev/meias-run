import re
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.db.models import Count, F, Func, Q, QuerySet, TextChoices, Value
from django.db.models.functions import Lower

from apps.orders.models import Order

ACCENTED = "áàâãäéèêëíìîïóòôõöúùûüç"
PLAIN = "aaaaaeeeeiiiiooooouuuuc"
WITHOUT_ACCENTS = str.maketrans(ACCENTED, PLAIN)
MIN_PHONE_DIGITS = 4


class Tab(TextChoices):
    TO_RESOLVE = "resolver", "Para resolver"
    AWAITING_PAYMENT = "aguardando", "Aguardando pagamento"
    DELIVERED = "entregues", "Entregues"
    CLOSED = "cancelados", "Cancelados"


TAB_FILTERS = {
    Tab.TO_RESOLVE: Q(needs_attention=True) | Q(status__in=[Order.Status.PLACED, Order.Status.PAID]),
    Tab.AWAITING_PAYMENT: Q(status=Order.Status.AWAITING_PAYMENT),
    Tab.DELIVERED: Q(status=Order.Status.DELIVERED),
    Tab.CLOSED: Q(status__in=[Order.Status.CANCELLED, Order.Status.EXPIRED]),
}


@dataclass(frozen=True)
class TimelineEvent:
    label: str
    moment: datetime | None


def orders_in(tab: Tab) -> QuerySet[Order]:
    return _with_details().filter(TAB_FILTERS[tab]).order_by("-needs_attention", "-created_at")


def search_orders(text: str) -> QuerySet[Order]:
    name = text.lower().translate(WITHOUT_ACCENTS)
    digits = re.sub(r"\D", "", text)
    matches = Q(code__iexact=text.lstrip("#")) | Q(plain_name__contains=name)

    if len(digits) >= MIN_PHONE_DIGITS:
        matches |= Q(customer_phone__contains=digits)

    return _with_details().alias(plain_name=_plain(F("customer_name"))).filter(matches)


def count_by_tab() -> dict[str, int]:
    return Order.objects.aggregate(
        **{tab.value: Count("id", filter=condition) for tab, condition in TAB_FILTERS.items()}
    )


def resolve_attention(order_id: UUID) -> None:
    Order.objects.filter(id=order_id).update(needs_attention=False, attention_reason="")


def timeline(order: Order) -> list[TimelineEvent]:
    events = [TimelineEvent("Pedido feito", order.created_at)]

    if order.paid_at:
        events.append(TimelineEvent("Pagamento recebido", order.paid_at))

    if order.delivered_at:
        events.append(TimelineEvent("Meias entregues", order.delivered_at))

    if order.status == Order.Status.CANCELLED:
        events.append(TimelineEvent("Pedido cancelado", None))

    if order.status == Order.Status.EXPIRED:
        events.append(TimelineEvent("O prazo da reserva acabou", order.reserved_until))

    return events


def _with_details() -> QuerySet[Order]:
    return Order.objects.select_related("meeting_point").prefetch_related("items")


def _plain(name: F) -> Func:
    return Func(Lower(name), Value(ACCENTED), Value(PLAIN), function="TRANSLATE")
