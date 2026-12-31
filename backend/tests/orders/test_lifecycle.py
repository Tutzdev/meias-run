from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.orders.models import Order
from apps.orders.services import lifecycle
from apps.orders.services.lifecycle import TRANSITIONS, InvalidTransition
from apps.store.models import MeetingPoint
from tests.support.checkout import stock_of
from tests.support.factories import make_order, make_variant

pytestmark = pytest.mark.django_db

Status = Order.Status
NOW = timezone.now()
PAST = NOW - timedelta(minutes=1)
FUTURE = NOW + timedelta(minutes=1)


@pytest.fixture
def variant():
    return make_variant(stock=5)


def make_online_order(variant, **overrides):
    values = {
        "status": Status.AWAITING_PAYMENT,
        "payment_method": Order.PaymentMethod.ONLINE,
        "reserved_until": FUTURE,
    }
    return make_order(variant, 2, **(values | overrides))


def test_every_status_has_an_entry_in_the_transitions_table():
    assert set(TRANSITIONS) == set(Status)


def test_payment_ends_the_hold_and_keeps_the_stock_taken(variant):
    order = lifecycle.mark_paid(make_online_order(variant).id, NOW)

    assert (order.status, order.paid_at, order.reserved_until) == (Status.PAID, NOW, None)
    assert stock_of(variant) == 5


def test_a_second_payment_notice_changes_nothing(variant):
    order = lifecycle.mark_paid(make_online_order(variant).id, NOW)

    again = lifecycle.mark_paid(order.id, NOW + timedelta(hours=1))

    assert again.paid_at == NOW


def test_a_payment_notice_repeated_after_the_owner_cancelled_does_not_reopen_the_order(variant):
    order = lifecycle.mark_paid(make_online_order(variant).id, NOW)
    lifecycle.cancel(order.id, NOW)

    assert lifecycle.mark_paid(order.id, NOW).status == Status.CANCELLED
    assert stock_of(variant) == 7


def test_a_payment_after_the_deadline_is_accepted_while_the_stock_is_still_held(variant):
    order = lifecycle.mark_paid(make_online_order(variant, reserved_until=PAST).id, NOW)

    assert order.status == Status.PAID
    assert not order.needs_attention
    assert lifecycle.expire_overdue(NOW) == 0
    assert stock_of(variant) == 5


def test_a_payment_after_expiry_takes_the_stock_again(variant):
    order = make_online_order(variant, reserved_until=PAST)
    lifecycle.expire_overdue(NOW)
    assert stock_of(variant) == 7

    paid = lifecycle.mark_paid(order.id, NOW)

    assert paid.status == Status.PAID
    assert not paid.needs_attention
    assert stock_of(variant) == 5


def test_a_late_payment_without_stock_is_flagged_and_cancelling_it_does_not_create_stock(variant):
    order = make_online_order(variant, status=Status.EXPIRED, reserved_until=PAST)
    type(variant).objects.update(stock=1)

    paid = lifecycle.mark_paid(order.id, NOW)

    assert paid.status == Status.PAID
    assert paid.needs_attention
    assert paid.attention_reason
    assert stock_of(variant) == 1

    lifecycle.cancel(order.id, NOW)
    assert stock_of(variant) == 1


def test_a_late_payment_takes_all_the_items_or_none(variant):
    order = make_online_order(variant, status=Status.EXPIRED, reserved_until=PAST)
    sold_out = make_variant(stock=0)
    order.items.create(
        variant=sold_out,
        product_name="Outra",
        color_name="Azul",
        size="39-43",
        unit_price=10,
        quantity=1,
    )

    assert lifecycle.mark_paid(order.id, NOW).needs_attention
    assert (stock_of(variant), stock_of(sold_out)) == (5, 0)


def test_a_late_payment_for_a_deleted_variant_is_flagged(variant):
    order = make_online_order(variant, status=Status.EXPIRED, reserved_until=PAST)
    variant.delete()

    assert lifecycle.mark_paid(order.id, NOW).needs_attention


def test_a_payment_after_cancellation_warns_the_owner_even_with_stock(variant):
    order = lifecycle.mark_paid(make_online_order(variant, status=Status.CANCELLED).id, NOW)

    assert order.needs_attention
    assert stock_of(variant) == 3


def test_delivering_an_arranged_order_also_records_the_payment(variant):
    order = lifecycle.mark_delivered(make_order(variant).id, NOW)

    assert (order.status, order.delivered_at, order.paid_at) == (Status.DELIVERED, NOW, NOW)


def test_delivering_keeps_the_original_payment_date(variant):
    order = make_order(variant, status=Status.PAID, paid_at=PAST)

    assert lifecycle.mark_delivered(order.id, NOW).paid_at == PAST


@pytest.mark.parametrize("status", [Status.AWAITING_PAYMENT, Status.PLACED, Status.PAID])
def test_cancelling_returns_the_stock_once(variant, status):
    order = make_order(variant, 2, status=status)

    lifecycle.cancel(order.id, NOW)

    with pytest.raises(InvalidTransition):
        lifecycle.cancel(order.id, NOW)

    assert stock_of(variant) == 7


@pytest.mark.parametrize("status", [Status.AWAITING_PAYMENT, Status.CANCELLED, Status.EXPIRED, Status.DELIVERED])
def test_only_open_orders_can_be_delivered(status):
    with pytest.raises(InvalidTransition):
        lifecycle.mark_delivered(make_order(status=status).id, NOW)


@pytest.mark.parametrize("status", [Status.CANCELLED, Status.EXPIRED, Status.DELIVERED])
def test_finished_orders_can_not_be_cancelled(status):
    with pytest.raises(InvalidTransition):
        lifecycle.cancel(make_order(status=status).id, NOW)


def test_expiry_returns_the_stock_once_and_only_for_overdue_unpaid_orders(variant):
    overdue = make_online_order(variant, reserved_until=PAST)
    make_online_order(variant, reserved_until=FUTURE)
    make_order(variant, status=Status.PLACED, reserved_until=None)
    make_order(variant, status=Status.PAID, reserved_until=PAST)

    assert lifecycle.expire_overdue(NOW) == 1
    assert lifecycle.expire_overdue(NOW) == 0

    overdue.refresh_from_db()
    assert overdue.status == Status.EXPIRED
    assert stock_of(variant) == 7


def test_the_expiry_command_reports_how_many_orders_expired(variant, capsys):
    make_online_order(variant, reserved_until=PAST)

    call_command("expire_orders")

    assert "Pedidos expirados: 1" in capsys.readouterr().out


def test_only_an_order_inside_its_hold_is_payable(variant):
    assert lifecycle.is_payable(make_online_order(variant), NOW)
    assert not lifecycle.is_payable(make_online_order(variant, reserved_until=PAST), NOW)
    assert not lifecycle.is_payable(make_order(variant), NOW)


def test_a_confirmed_arrangement_never_expires(variant):
    order = make_order(variant, reserved_until=PAST)

    lifecycle.confirm_arrangement(order.id, NOW)
    confirmed = lifecycle.confirm_arrangement(order.id, NOW)

    assert (confirmed.status, confirmed.reserved_until) == (Status.PLACED, None)
    assert lifecycle.expire_overdue(NOW + timedelta(days=30)) == 0
    assert stock_of(variant) == 5


def test_a_confirmed_arrangement_still_returns_the_stock_when_cancelled(variant):
    order = make_order(variant, 2, reserved_until=FUTURE)
    lifecycle.confirm_arrangement(order.id, NOW)

    lifecycle.cancel(order.id, NOW)

    assert stock_of(variant) == 7


@pytest.mark.parametrize("status", [status for status in Status if status != Status.PLACED])
def test_only_an_arranged_order_can_be_confirmed(status):
    with pytest.raises(InvalidTransition):
        lifecycle.confirm_arrangement(make_order(status=status).id, NOW)


@pytest.mark.parametrize("status", lifecycle.FINISHED_STATUSES)
def test_anonymizing_erases_the_customer_and_keeps_the_sale(status):
    order = make_order(
        status=status,
        meeting_point=MeetingPoint.objects.create(name="Praça Brasil"),
        location_note="Perto do mercado",
        customer_note="Sou alto",
    )

    lifecycle.anonymize(order.id, NOW)
    clean = lifecycle.anonymize(order.id, NOW)
    clean.refresh_from_db()

    assert clean.customer_name == "Cliente removido"
    assert (clean.customer_phone, clean.location_note, clean.customer_note, clean.meeting_point) == ("", "", "", None)
    assert (clean.status, clean.total, clean.items.count()) == (status, order.total, 1)


@pytest.mark.parametrize("status", Order.OPEN_STATUSES)
def test_an_open_order_can_not_be_anonymized(status):
    with pytest.raises(InvalidTransition):
        lifecycle.anonymize(make_order(status=status).id, NOW)


def test_flagging_keeps_the_reason_inside_the_column():
    order = make_order()

    lifecycle.flag_attention(order.id, "x" * 500)

    order.refresh_from_db()
    assert order.needs_attention
    assert len(order.attention_reason) == 200


def test_an_unknown_order_is_an_error():
    with pytest.raises(Order.DoesNotExist):
        lifecycle.mark_paid(uuid4(), NOW)
