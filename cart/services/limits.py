from dataclasses import dataclass

from django.conf import settings

from cart.services.cart import Cart
from catalog.models import Variant


class VariantUnavailable(Exception):
    pass


@dataclass(frozen=True)
class CartChange:
    variant: Variant
    wanted: int
    quantity: int

    @property
    def is_limited(self) -> bool:
        return self.quantity < self.wanted

    @property
    def limited_by_stock(self) -> bool:
        return self.is_limited and self.quantity < settings.ORDER_MAX_UNITS_PER_ITEM


def add_to_cart(cart: Cart, variant_id: int, quantity: int) -> CartChange:
    return change_quantity(cart, variant_id, cart.quantity_of(variant_id) + quantity)


def change_quantity(cart: Cart, variant_id: int, wanted: int) -> CartChange:
    variant = (
        Variant.objects.filter(id=variant_id, colorway__product__is_active=True)
        .select_related("colorway__product")
        .first()
    )

    if variant is None:
        cart.remove(variant_id)
        raise VariantUnavailable

    return _apply(cart, variant, wanted)


def fit_to_stock(cart: Cart) -> list[CartChange]:
    return [_apply(cart, line.variant, line.quantity) for line in cart.lines() if line.quantity > _limit(line.variant)]


def _apply(cart: Cart, variant: Variant, wanted: int) -> CartChange:
    quantity = min(wanted, _limit(variant))
    cart.set_quantity(variant.id, quantity)

    return CartChange(variant, wanted, quantity)


def _limit(variant: Variant) -> int:
    return min(variant.stock, settings.ORDER_MAX_UNITS_PER_ITEM)
