from datetime import datetime
from uuid import UUID

from orders.models import Order


class InvalidTransition(Exception):
    pass


def mark_paid(order_id: UUID, now: datetime) -> Order:
    raise NotImplementedError


def mark_delivered(order_id: UUID, now: datetime) -> Order:
    raise NotImplementedError


def cancel(order_id: UUID, now: datetime) -> Order:
    raise NotImplementedError


def flag_attention(order_id: UUID, reason: str) -> None:
    raise NotImplementedError


def expire_overdue(now: datetime) -> int:
    raise NotImplementedError
