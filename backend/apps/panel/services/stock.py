from collections.abc import Collection, Sequence
from dataclasses import dataclass

from django.db import transaction
from django.db.models import Sum

from apps.catalog.models import Variant
from apps.orders.models import Order, OrderItem


@dataclass(frozen=True)
class StockEdit:
    variant_id: int
    shown: int
    wanted: int

    @property
    def difference(self) -> int:
        return self.wanted - self.shown


@dataclass(frozen=True)
class StockSurprise:
    variant: Variant
    shown: int
    found: int
    current: int

    def __str__(self) -> str:
        return (
            f"O estoque de {self.variant.colorway.name}, {self.variant.get_size_display()}, mudou de "
            f"{self.shown} para {self.found} enquanto você editava. Com a sua mudança, ficou em {self.current}."
        )


@transaction.atomic
def apply_edits(edits: Sequence[StockEdit]) -> list[StockSurprise]:
    changes = {edit.variant_id: edit for edit in edits if edit.difference}
    variants = (
        Variant.objects.select_for_update(of=("self",)).filter(id__in=changes).select_related("colorway").order_by("id")
    )

    surprises = [_apply(variant, changes[variant.id]) for variant in variants]
    return [surprise for surprise in surprises if surprise]


def reserved_units(variant_ids: Collection[int]) -> dict[int, int]:
    rows = (
        OrderItem.objects.filter(variant_id__in=variant_ids, order__status__in=Order.OPEN_STATUSES)
        .exclude(order__status=Order.Status.PAID, order__reserved_until__isnull=False)
        .values("variant_id")
        .annotate(units=Sum("quantity"))
    )
    return {row["variant_id"]: row["units"] for row in rows}


def _apply(variant: Variant, edit: StockEdit) -> StockSurprise | None:
    found = variant.stock
    variant.stock = max(found + edit.difference, 0)
    variant.save(update_fields=["stock"])

    if found == edit.shown:
        return None

    return StockSurprise(variant, edit.shown, found, variant.stock)
