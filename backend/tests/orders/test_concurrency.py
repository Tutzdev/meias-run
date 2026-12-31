from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from django.db import connection
from django.utils import timezone

from apps.orders.models import Order
from apps.orders.services import lifecycle
from apps.orders.services.lifecycle import InvalidTransition
from apps.orders.services.placement import OutOfStock, TooManyOpenOrders, place_order
from tests.support.checkout import cart_line, checkout_data, stock_of
from tests.support.factories import make_order, make_variant, open_store

pytestmark = pytest.mark.django_db(transaction=True)

NOW = timezone.now()
PAST = NOW - timedelta(minutes=1)
ROUNDS = 10
RESULT_TIMEOUT_SECONDS = 30


def run_together(*actions):
    barrier = Barrier(len(actions))

    def run(action):
        try:
            connection.ensure_connection()
            barrier.wait()
            return action()
        except Exception as error:
            return error
        finally:
            connection.close()

    with ThreadPoolExecutor(len(actions)) as pool:
        futures = [pool.submit(run, action) for action in actions]
        return [future.result(timeout=RESULT_TIMEOUT_SECONDS) for future in futures]


def phone(number):
    return f"552498888{number:04d}"


def buy(lines, **data):
    return lambda: place_order(checkout_data(**data), lines, NOW)


@pytest.fixture(autouse=True)
def store():
    return open_store()


def test_the_last_pair_is_sold_to_exactly_one_of_many_buyers():
    variant = make_variant(stock=1)
    buyers = [buy([cart_line(variant)], customer_phone=phone(number)) for number in range(12)]

    results = run_together(*buyers)

    assert sum(isinstance(result, Order) for result in results) == 1
    assert sum(isinstance(result, OutOfStock) for result in results) == 11
    assert Order.objects.count() == 1
    assert stock_of(variant) == 0


@pytest.mark.parametrize("phones", [(1, 1, 1, 1, 1, 1), (1, 2, 3, 4, 5, 6)], ids=["same_phone", "edited_phone"])
def test_submitting_the_same_checkout_at_once_creates_one_order(settings, phones):
    settings.ORDER_MAX_OPEN_PER_PHONE = 1
    variant = make_variant(stock=1)
    key = checkout_data().checkout_key

    results = run_together(
        *(buy([cart_line(variant)], checkout_key=key, customer_phone=phone(number)) for number in phones)
    )

    assert len({result.id for result in results}) == 1
    assert Order.objects.count() == 1
    assert stock_of(variant) == 0


def test_the_limit_per_phone_holds_when_the_orders_arrive_together(settings):
    settings.ORDER_MAX_OPEN_PER_PHONE = 2
    lines = [cart_line(make_variant(stock=50))]

    results = run_together(*(buy(lines) for _ in range(8)))

    assert Order.objects.count() == 2
    assert sum(isinstance(result, TooManyOpenOrders) for result in results) == 6


def test_carts_in_opposite_order_do_not_deadlock():
    first, second = make_variant(stock=100), make_variant(stock=100)
    forward = [cart_line(first), cart_line(second)]
    backward = [cart_line(second), cart_line(first)]

    for round_number in range(ROUNDS):
        results = run_together(
            *(
                buy(lines, customer_phone=phone(round_number * 10 + index))
                for index, lines in enumerate([forward, backward] * 3)
            )
        )
        assert all(isinstance(result, Order) for result in results), results

    assert (stock_of(first), stock_of(second)) == (40, 40)


def test_cancelling_and_expiring_at_once_return_the_stock_once():
    variant = make_variant(stock=0)

    for round_number in range(1, ROUNDS + 1):
        order = make_order(variant, reserved_until=PAST)

        cancelled, expired = run_together(
            lambda order=order: lifecycle.cancel(order.id, NOW),
            lambda: lifecycle.expire_overdue(NOW),
        )

        assert isinstance(cancelled, Order) != (expired == 1)
        assert isinstance(cancelled, Order | InvalidTransition)
        assert stock_of(variant) == round_number


def test_paying_and_expiring_at_once_always_end_paid_with_the_stock_taken():
    variant = make_variant(stock=3)

    for _ in range(ROUNDS):
        order = make_order(
            variant,
            status=Order.Status.AWAITING_PAYMENT,
            payment_method=Order.PaymentMethod.ONLINE,
            reserved_until=PAST,
        )

        run_together(
            lambda order=order: lifecycle.mark_paid(order.id, NOW),
            lambda: lifecycle.expire_overdue(NOW),
        )

        order.refresh_from_db()
        assert order.status == Order.Status.PAID
        assert not order.needs_attention
        assert stock_of(variant) == 3


def test_two_late_payments_for_the_last_pair_flag_only_one_order():
    variant = make_variant(stock=1)
    orders = [make_order(variant, status=Order.Status.EXPIRED, reserved_until=PAST) for _ in range(2)]

    run_together(*(lambda order=order: lifecycle.mark_paid(order.id, NOW) for order in orders))

    assert Order.objects.filter(status=Order.Status.PAID).count() == 2
    assert Order.objects.filter(needs_attention=True).count() == 1
    assert stock_of(variant) == 0


def test_a_payment_notice_received_twice_at_once_notifies_the_owner_once(settings, mailoutbox):
    settings.ORDER_NOTIFICATION_EMAIL = "dono@example.com"
    order = make_order(
        status=Order.Status.AWAITING_PAYMENT,
        payment_method=Order.PaymentMethod.ONLINE,
        reserved_until=NOW + timedelta(minutes=5),
    )

    results = run_together(*[lambda: lifecycle.mark_paid(order.id, NOW)] * 5)

    assert all(result.status == Order.Status.PAID for result in results)
    assert len(mailoutbox) == 1
