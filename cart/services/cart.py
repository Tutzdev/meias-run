from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from functools import cached_property

from django.conf import settings
from django.contrib.sessions.backends.base import SessionBase

from catalog.models import Variant

SESSION_KEY = "cart"


@dataclass(frozen=True)
class CartLine:
    variant: Variant
    quantity: int
    unit_price: Decimal

    @property
    def subtotal(self) -> Decimal:
        return self.unit_price * self.quantity


class Cart:
    def __init__(self, session: SessionBase) -> None:
        self._session = session

    def add(self, variant_id: int, quantity: int = 1) -> None:
        self.set_quantity(variant_id, self._quantities.get(str(variant_id), 0) + quantity)

    def set_quantity(self, variant_id: int, quantity: int) -> None:
        quantities = dict(self._quantities)
        quantities.pop(str(variant_id), None)

        if quantity > 0:
            quantities[str(variant_id)] = min(quantity, settings.ORDER_MAX_UNITS_PER_ITEM)

        self._save(quantities)

    def remove(self, variant_id: int) -> None:
        self._save({key: value for key, value in self._quantities.items() if key != str(variant_id)})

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
