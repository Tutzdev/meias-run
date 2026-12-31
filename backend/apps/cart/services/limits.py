from dataclasses import dataclass

from django.conf import settings

from apps.cart.services.cart import Cart
from apps.catalog.models import Variant


class VariantUnavailable(Exception):
    pass


@dataclass(frozen=True)
class CartChange:
    variant: Variant
    wanted: int
    quantity: int
    limited_by_order: bool = False

    @property
    def is_limited(self) -> bool:
        return self.quantity < self.wanted

    @property
    def limited_by_stock(self) -> bool:
        return self.is_limited and not self.limited_by_order and self.quantity < settings.ORDER_MAX_UNITS_PER_ITEM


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
    allowed = min(wanted, _limit(variant))
    quantity = min(allowed, _room_for(cart, variant))
    cart.set_quantity(variant.id, quantity)

    return CartChange(variant, wanted, quantity, limited_by_order=quantity < allowed)


def _room_for(cart: Cart, variant: Variant) -> int:
    others = sum(line.quantity for line in cart.lines() if line.variant != variant)
    return max(settings.ORDER_MAX_UNITS - others, 0)


def _limit(variant: Variant) -> int:
    return min(variant.stock, settings.ORDER_MAX_UNITS_PER_ITEM)
