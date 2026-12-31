from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.catalog.models import Product
from apps.orders.models import Order
from apps.orders.services.placement import (
    EmptyCart,
    OutOfStock,
    StoreClosed,
    TooManyOpenOrders,
    TotalChanged,
    place_order,
)
from tests.support.checkout import cart_line, checkout_data, stock_of
from tests.support.factories import make_order, make_product, make_variant, open_store

pytestmark = pytest.mark.django_db

NOW = timezone.now()


@pytest.fixture(autouse=True)
def store():
    return open_store()


def test_an_order_takes_the_stock_and_keeps_a_copy_of_the_items():
    variant = make_variant(stock=5, name="Azul")

    order = place_order(checkout_data(), [cart_line(variant, 2)], NOW)
    Product.objects.update(name="Outro nome", price=Decimal("99.00"))

    item = order.items.get()
    assert stock_of(variant) == 3
    assert order.total == Decimal("39.80")
    assert (item.product_name, item.color_name) == (variant.colorway.product.name, "Azul")
    assert (item.size, item.unit_price, item.quantity) == ("39-43", Decimal("19.90"), 2)
    assert order.terms_version == "1"
    assert order.terms_accepted_at == NOW


def test_an_arranged_order_is_held_longer_than_an_online_one(settings):
    settings.ORDER_ONLINE_HOLD = timedelta(minutes=30)
    settings.ORDER_ARRANGED_HOLD = timedelta(hours=48)
    line = cart_line(make_variant())

    arranged = place_order(checkout_data(), [line], NOW)
    online = place_order(checkout_data(payment_method=Order.PaymentMethod.ONLINE), [line], NOW)

    assert (arranged.status, arranged.reserved_until) == (Order.Status.PLACED, NOW + timedelta(hours=48))
    assert (online.status, online.reserved_until) == (Order.Status.AWAITING_PAYMENT, NOW + timedelta(minutes=30))


def test_the_same_checkout_twice_gives_the_same_order():
    variant = make_variant(stock=5)
    data = checkout_data()

    first = place_order(data, [cart_line(variant)], NOW)
    second = place_order(data, [], NOW)

    assert first == second
    assert stock_of(variant) == 4


def test_a_repeated_checkout_works_after_the_store_closes(store):
    data = checkout_data()
    order = place_order(data, [cart_line(make_variant())], NOW)
    store.accepting_orders = False
    store.save()

    assert place_order(data, [], NOW) == order


def test_out_of_stock_tells_every_missing_item_and_takes_nothing():
    plenty, short, gone = make_variant(stock=9), make_variant(stock=1), make_variant(stock=0)
    lines = [cart_line(plenty, 2), cart_line(short, 3), cart_line(gone, 1)]

    with pytest.raises(OutOfStock) as error:
        place_order(checkout_data(), lines, NOW)

    assert [(line.variant, line.wanted, line.left) for line in error.value.lines] == [(short, 3, 1), (gone, 1, 0)]
    assert (stock_of(plenty), stock_of(short)) == (9, 1)
    assert not Order.objects.exists()


def test_a_product_hidden_during_the_checkout_is_not_sold():
    variant = make_variant(product=make_product(is_active=False))

    with pytest.raises(OutOfStock) as error:
        place_order(checkout_data(), [cart_line(variant)], NOW)

    assert error.value.lines[0].left == 0


def test_a_price_that_changed_after_the_customer_saw_it_stops_the_order():
    variant = make_variant(stock=5)
    line = cart_line(variant)
    Product.objects.update(price=Decimal("25.00"))

    with pytest.raises(TotalChanged):
        place_order(checkout_data(), [line], NOW, expected_total=Decimal("19.90"))

    assert stock_of(variant) == 5
    assert place_order(checkout_data(), [line], NOW, expected_total=Decimal("25.00")).total == Decimal("25.00")


def test_an_empty_cart_does_not_become_an_order():
    with pytest.raises(EmptyCart):
        place_order(checkout_data(), [], NOW)


def test_a_closed_store_only_sells_to_staff(store):
    store.accepting_orders = False
    store.save()
    lines = [cart_line(make_variant())]

    with pytest.raises(StoreClosed):
        place_order(checkout_data(), lines, NOW)

    assert place_order(checkout_data(), lines, NOW, allow_closed=True)


def test_a_phone_with_too_many_unpaid_orders_has_to_wait(settings):
    settings.ORDER_MAX_OPEN_PER_PHONE = 2
    lines = [cart_line(make_variant())]
    make_order(status=Order.Status.PLACED)
    make_order(status=Order.Status.AWAITING_PAYMENT, reserved_until=NOW + timedelta(minutes=5))

    with pytest.raises(TooManyOpenOrders):
        place_order(checkout_data(), lines, NOW)

    assert place_order(checkout_data(customer_phone="5524977776666"), lines, NOW)


def test_finished_paid_and_overdue_orders_do_not_count_for_the_limit(settings):
    settings.ORDER_MAX_OPEN_PER_PHONE = 1
    make_order(status=Order.Status.PAID)
    make_order(status=Order.Status.DELIVERED)
    make_order(status=Order.Status.CANCELLED)
    make_order(status=Order.Status.AWAITING_PAYMENT, reserved_until=NOW - timedelta(minutes=1))

    assert place_order(checkout_data(), [cart_line(make_variant())], NOW)
