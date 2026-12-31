from datetime import datetime
from enum import StrEnum

from apps.orders.models import Order
from apps.orders.services.lifecycle import is_overdue


class Stage(StrEnum):
    PAYING = "paying"
    ARRANGING = "arranging"
    PAID = "paid"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


STAGES = {
    Order.Status.AWAITING_PAYMENT: Stage.PAYING,
    Order.Status.PLACED: Stage.ARRANGING,
    Order.Status.PAID: Stage.PAID,
    Order.Status.DELIVERED: Stage.DELIVERED,
    Order.Status.CANCELLED: Stage.CANCELLED,
    Order.Status.EXPIRED: Stage.EXPIRED,
}


def stage_of(order: Order, now: datetime) -> Stage:
    return Stage.EXPIRED if is_overdue(order, now) else STAGES[Order.Status(order.status)]
