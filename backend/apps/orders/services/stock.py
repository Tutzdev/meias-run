from collections.abc import Iterable
from dataclasses import dataclass

from django.db.models import F

from apps.catalog.models import Variant


@dataclass(frozen=True)
class StockMove:
    variant_id: int
    quantity: int


def take(moves: Iterable[StockMove]) -> list[int]:
    """Returns the ids of the variants that did not have enough stock. The caller rolls back."""
    return [move.variant_id for move in _in_lock_order(moves) if not _take(move)]


def put_back(moves: Iterable[StockMove]) -> None:
    for move in _in_lock_order(moves):
        Variant.objects.filter(id=move.variant_id).update(stock=F("stock") + move.quantity)


def _take(move: StockMove) -> bool:
    updated = Variant.objects.filter(id=move.variant_id, stock__gte=move.quantity).update(
        stock=F("stock") - move.quantity
    )
    return updated == 1


def _in_lock_order(moves: Iterable[StockMove]) -> list[StockMove]:
    return sorted(moves, key=lambda move: move.variant_id)
