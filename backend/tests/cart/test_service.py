from decimal import Decimal

import pytest
from django.contrib.sessions.backends.db import SessionStore

from apps.cart.services.cart import Cart
from tests.support.factories import make_product, make_variant

pytestmark = pytest.mark.django_db


@pytest.fixture
def cart():
    return Cart(SessionStore())


def test_adding_the_same_variant_sums_the_quantity(cart):
    variant = make_variant()

    cart.add(variant.id)
    cart.add(variant.id, 2)

    assert cart.count == 3
    assert cart.total == Decimal("59.70")


def test_quantity_never_passes_the_limit_per_item(cart, settings):
    settings.ORDER_MAX_UNITS_PER_ITEM = 4
    variant = make_variant()

    cart.add(variant.id, 50)

    assert cart.lines()[0].quantity == 4


def test_zero_quantity_removes_the_line(cart):
    variant = make_variant()
    cart.add(variant.id)

    cart.set_quantity(variant.id, 0)
    cart.set_quantity(variant.id, 0)

    assert cart.lines() == []


def test_a_hidden_product_leaves_the_cart_and_the_count(cart):
    variant = make_variant(product=make_product(is_active=False))

    cart.add(variant.id)

    assert cart.lines() == []
    assert cart.count == 0


def test_the_price_comes_from_the_database(cart):
    variant = make_variant()
    cart.add(variant.id)
    cart.lines()

    variant.colorway.product.price = Decimal("25.00")
    variant.colorway.product.save()

    assert Cart(cart._session).total == Decimal("25.00")
