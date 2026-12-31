from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from functools import cached_property

from django.conf import settings
from django.contrib.sessions.backends.base import SessionBase

from apps.catalog.models import Variant

SESSION_KEY = "cart"


@dataclass(frozen=True)
class CartLine:
    variant: Variant
    quantity: int
    unit_price: Decimal

    @property
    def subtotal(self) -> Decimal:
        return self.unit_price * self.quantity

    @property
    def can_increase(self) -> bool:
        return self.quantity < min(self.variant.stock, settings.ORDER_MAX_UNITS_PER_ITEM)


class Cart:
    def __init__(self, session: SessionBase) -> None:
        self._session = session

    def add(self, variant_id: int, quantity: int = 1) -> None:
        self.set_quantity(variant_id, self.quantity_of(variant_id) + quantity)

    def set_quantity(self, variant_id: int, quantity: int) -> None:
        quantities = dict(self._quantities)

        if quantity > 0:
            quantities[str(variant_id)] = min(quantity, settings.ORDER_MAX_UNITS_PER_ITEM)
        else:
            quantities.pop(str(variant_id), None)

        if quantities != self._quantities:
            self._save(quantities)

    def quantity_of(self, variant_id: int) -> int:
        return self._quantities.get(str(variant_id), 0)

    def remove(self, variant_id: int) -> None:
        self.set_quantity(variant_id, 0)

    def clear(self) -> None:
        self._save({})

    def lines(self) -> list[CartLine]:
        return self._lines

    @property
    def total(self) -> Decimal:
        return sum((line.subtotal for line in self._lines), Decimal("0.00"))

    @property
    def count(self) -> int:
        return sum(line.quantity for line in self._lines)

    @property
    def _quantities(self) -> Mapping[str, int]:
        return self._session.get(SESSION_KEY, {})

    @cached_property
    def _lines(self) -> list[CartLine]:
        if not self._quantities:
            return []

        variants = (
            Variant.objects.filter(id__in=self._quantities, colorway__product__is_active=True)
            .select_related("colorway__product")
            .order_by("id")
        )

        return [
            CartLine(variant, self._quantities[str(variant.id)], variant.colorway.product.price) for variant in variants
        ]

    def _save(self, quantities: Mapping[str, int]) -> None:
        self._session[SESSION_KEY] = dict(quantities)
        self.__dict__.pop("_lines", None)
