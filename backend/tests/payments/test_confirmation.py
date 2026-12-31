import hashlib
import hmac
from datetime import timedelta
from threading import Barrier, Thread
from uuid import uuid4

import pytest
import requests
import responses
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.orders.models import Order
from apps.orders.services import lifecycle
from apps.payments.models import Checkout, Payment
from apps.payments.services.mercadopago import ORDERS_URL
from tests.support.factories import make_order, make_variant

REFERENCE = "ORDTST01KS5AJ6HTK2HRQ3XJ3C2JCKP9"
OTHER_REFERENCE = "ORDTST01KS5AJ6HTK2HRQ3XJ3C2JCKP0"
PAYMENT_ID = "PAY01J67CQQH5904WDBVZEM4JMEP3"
OTHER_PAYMENT_ID = "PAY01J67CQQH5904WDBVZEM4JMEP4"
SECRET = "webhook-secret"
REQUEST_ID = "2066ca19-c6f1-498a-be75-1923005edd06"
TIMESTAMP = "1742505638683"
WEBHOOK_URL = "/pagamento/webhook/"

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def mercado_pago(settings):
    settings.MERCADOPAGO_ENABLED = True
    settings.MERCADOPAGO_ACCESS_TOKEN = "fake-token"
    settings.MERCADOPAGO_WEBHOOK_SECRET = SECRET
    settings.MERCADOPAGO_LIVE_MODE = False

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


@pytest.fixture
def order():
    return online_order()


def online_order(**overrides):
    values = {
        "status": Order.Status.AWAITING_PAYMENT,
        "payment_method": Order.PaymentMethod.ONLINE,
        "reserved_until": timezone.now() + timedelta(minutes=20),
    }
    order = make_order(**(values | overrides))
    Checkout.objects.create(
        order=order,
        provider_reference=REFERENCE,
        redirect_url=f"https://www.mercadopago.com.br/checkout/v1/redirect?order_id={REFERENCE}",
    )
    return order


def payment(order, **overrides):
    values = {
        "id": PAYMENT_ID,
        "amount": f"{order.total}",
        "paid_amount": f"{order.total}",
        "status": "processed",
        "status_detail": "accredited",
        "payment_method": {"id": "master", "type": "credit_card"},
    }
    return values | overrides


def will_read(mock, order, *payments, reference=REFERENCE, **overrides):
    values = {
        "id": reference,
        "status": "processed",
        "external_reference": str(order.id),
        "total_amount": f"{order.total}",
        "currency": "BRL",
        "transactions": {"payments": list(payments)},
    }
    mock.upsert(responses.GET, f"{ORDERS_URL}/{reference}", json=values | overrides)


def sign(resource_id, secret=SECRET):
    manifest = f"id:{resource_id};request-id:{REQUEST_ID};ts:{TIMESTAMP};"
    digest = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    return f"ts={TIMESTAMP},v1={digest}"


def notify(client, reference=REFERENCE, topic="order", signature=None, **extra):
    return client.post(
        f"{WEBHOOK_URL}?data.id={reference}&type={topic}",
        data={"action": "order.processed"},
        content_type="application/json",
        headers={"x-signature": signature or sign(reference.lower()), "x-request-id": REQUEST_ID},
        **extra,
    )


def test_an_approved_payment_marks_the_order_as_paid(client, order, mercado_pago):
    will_read(mercado_pago, order, payment(order))

    assert notify(client).status_code == 200

    order.refresh_from_db()
    stored = Payment.objects.get()
    assert (order.status, order.needs_attention) == (Order.Status.PAID, False)
    assert (stored.provider_payment_id, stored.status) == (PAYMENT_ID, Payment.Status.APPROVED)
    assert (stored.amount, stored.method) == (order.total, "Cartão de crédito")


def test_a_repeated_webhook_changes_nothing(client, order, mercado_pago):
    will_read(mercado_pago, order, payment(order))
    notify(client)
    order.refresh_from_db()
    paid_at = order.paid_at

    assert notify(client).status_code == 200

    order.refresh_from_db()
    assert (order.paid_at, order.needs_attention) == (paid_at, False)
    assert Payment.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_webhooks_store_one_payment(mercado_pago):
    order = online_order()
    will_read(mercado_pago, order, payment(order))
    barrier = Barrier(4, timeout=5)
    statuses = []

    def deliver():
        try:
            barrier.wait()
            statuses.append(notify(Client()).status_code)
        finally:
            connection.close()

    threads = [Thread(target=deliver) for _ in range(4)]

    for thread in threads:
        thread.start()

    for thread in threads:
        thread.join()

    order.refresh_from_db()
    assert statuses == [200] * 4
    assert (order.status, order.needs_attention) == (Order.Status.PAID, False)
    assert Payment.objects.count() == 1


@pytest.mark.parametrize(
    ("payment_overrides", "order_overrides", "reason"),
    [
        ({"amount": "1.00", "paid_amount": "1.00"}, {}, "R$ 1,00"),
        ({"paid_amount": "1.00"}, {}, "R$ 1,00"),
        ({}, {"total_amount": "500.00"}, "R$ 500,00"),
        ({}, {"currency": "ARS"}, "moeda"),
        ({}, {"currency": None}, "moeda"),
        ({}, {"id": "ORD01KS5AJ6HTK2HRQ3XJ3C2JCKP9"}, "ambiente"),
    ],
)
def test_a_payment_that_does_not_match_is_flagged_and_never_accepted(
    client, order, mercado_pago, payment_overrides, order_overrides, reason
):
    will_read(mercado_pago, order, payment(order, **payment_overrides), **order_overrides)

    assert notify(client).status_code == 200

    order.refresh_from_db()
    assert order.status == Order.Status.AWAITING_PAYMENT
    assert order.needs_attention
    assert reason in order.attention_reason
    assert not Payment.objects.exists()


@pytest.mark.parametrize(
    ("status", "detail", "stored"),
    [
        ("processing", "in_process", Payment.Status.PENDING),
        ("action_required", "waiting_transfer", Payment.Status.PENDING),
        ("processed", "something_new", Payment.Status.PENDING),
        ("something_new", "", Payment.Status.PENDING),
        ("failed", "rejected_by_issuer", Payment.Status.REJECTED),
        ("canceled", "canceled_transaction", Payment.Status.REJECTED),
    ],
)
def test_only_an_accredited_payment_confirms_the_order(client, order, mercado_pago, status, detail, stored):
    will_read(mercado_pago, order, payment(order, status=status, status_detail=detail))

    notify(client)

    order.refresh_from_db()
    assert (order.status, order.needs_attention) == (Order.Status.AWAITING_PAYMENT, False)
    assert Payment.objects.get().status == stored


def test_an_old_reading_never_undoes_an_approved_payment(client, order, mercado_pago):
    will_read(mercado_pago, order, payment(order))
    notify(client)
    will_read(mercado_pago, order, payment(order, status="processing", status_detail="in_process"))

    notify(client)

    assert Payment.objects.get().status == Payment.Status.APPROVED


@pytest.mark.parametrize(
    ("status", "detail", "reason"),
    [
        ("refunded", "refunded", "devolvido"),
        ("processed", "partially_refunded", "Parte do pagamento"),
        ("charged_back", "in_process", "contestou"),
    ],
)
def test_a_refund_or_chargeback_warns_the_owner_once(client, order, mercado_pago, status, detail, reason):
    will_read(mercado_pago, order, payment(order))
    notify(client)
    will_read(mercado_pago, order, payment(order, status=status, status_detail=detail))

    notify(client)

    order.refresh_from_db()
    assert order.status == Order.Status.PAID
    assert order.needs_attention
    assert reason in order.attention_reason
    assert Payment.objects.get().status == Payment.Status.REFUNDED

    Order.objects.update(needs_attention=False)
    notify(client)
    order.refresh_from_db()
    assert not order.needs_attention


def test_a_second_approved_payment_warns_the_owner(client, order, mercado_pago):
    will_read(mercado_pago, order, payment(order))
    notify(client)
    will_read(mercado_pago, order, payment(order, id=OTHER_PAYMENT_ID), reference=OTHER_REFERENCE)

    notify(client, OTHER_REFERENCE)

    order.refresh_from_db()
    assert "dois pagamentos" in order.attention_reason
    assert Payment.objects.filter(status=Payment.Status.APPROVED).count() == 2


@pytest.mark.parametrize(("stock", "flagged", "left"), [(3, False, 2), (0, True, 0)])
def test_a_late_payment_takes_the_stock_again_or_warns_the_owner(client, mercado_pago, stock, flagged, left):
    variant = make_variant(stock=stock)
    order = online_order(variant=variant, status=Order.Status.EXPIRED)
    will_read(mercado_pago, order, payment(order))

    notify(client)

    order.refresh_from_db()
    variant.refresh_from_db()
    assert (order.status, order.needs_attention) == (Order.Status.PAID, flagged)
    assert variant.stock == left


def test_a_payment_the_lifecycle_refuses_is_stored_and_flagged(client, order, mercado_pago, monkeypatch):
    def refuse(order_id, now):
        raise lifecycle.InvalidTransition

    monkeypatch.setattr(lifecycle, "mark_paid", refuse)
    will_read(mercado_pago, order, payment(order))

    assert notify(client).status_code == 200

    order.refresh_from_db()
    assert order.needs_attention
    assert Payment.objects.get().status == Payment.Status.APPROVED


def test_the_payment_and_the_order_are_saved_together(client, order, mercado_pago, monkeypatch):
    def crash(order_id, now):
        raise RuntimeError

    monkeypatch.setattr(lifecycle, "mark_paid", crash)
    will_read(mercado_pago, order, payment(order))
    client.raise_request_exception = False

    assert notify(client).status_code == 500
    assert not Payment.objects.exists()


@pytest.mark.parametrize(
    "signature",
    [
        "garbage",
        "ts=,v1=",
        f"ts={TIMESTAMP}",
        f"ts={TIMESTAMP},v1=ação",
        sign(REFERENCE.lower(), secret="another-secret"),
        sign(OTHER_REFERENCE.lower()),
    ],
)
def test_a_forged_signature_is_refused_before_calling_the_provider(client, order, mercado_pago, signature):
    assert notify(client, signature=signature).status_code == 401
    assert len(mercado_pago.calls) == 0


def test_accepts_the_id_signed_as_it_arrived(client, order, mercado_pago):
    will_read(mercado_pago, order, payment(order))

    assert notify(client, signature=sign(REFERENCE)).status_code == 200


def test_live_mode_requires_the_webhook_secret(client, settings, mercado_pago):
    settings.MERCADOPAGO_LIVE_MODE = True
    settings.MERCADOPAGO_WEBHOOK_SECRET = ""

    assert notify(client).status_code == 503
    assert len(mercado_pago.calls) == 0


@pytest.mark.parametrize(
    "reference",
    [
        "",
        "123456",
        "ORD../../v1/payments/1",
        "ORD01%2F..%2Fusers%2Fme",
        "ORDTST01KS5AJ6HTK2HRQ3%0A",
        "http://169.254.169.254/",
    ],
)
def test_a_garbage_id_never_reaches_the_provider(client, settings, mercado_pago, reference):
    settings.MERCADOPAGO_WEBHOOK_SECRET = ""

    assert notify(client, reference).status_code == 200
    assert len(mercado_pago.calls) == 0


def test_ignores_other_topics_and_unknown_orders(client, order, mercado_pago):
    assert notify(client, topic="topic_claims_integration_wh").status_code == 200
    assert len(mercado_pago.calls) == 0

    for external_reference in (str(uuid4()), "another-shop"):
        will_read(mercado_pago, order, payment(order), external_reference=external_reference)
        assert notify(client).status_code == 200

    mercado_pago.upsert(responses.GET, f"{ORDERS_URL}/{REFERENCE}", status=404)
    assert notify(client).status_code == 200
    assert not Payment.objects.exists()


@pytest.mark.parametrize(
    "failure", [{"body": requests.Timeout()}, {"status": 500}, {"status": 401}, {"json": {"id": REFERENCE}}]
)
def test_asks_for_a_retry_when_the_payment_could_not_be_read(client, order, mercado_pago, failure):
    mercado_pago.get(f"{ORDERS_URL}/{REFERENCE}", **failure)

    assert notify(client).status_code == 503


def test_refuses_big_bodies_other_methods_and_an_unconfigured_store(client, settings):
    assert notify(client, CONTENT_LENGTH=str(1024 * 1024)).status_code == 413
    assert client.get(WEBHOOK_URL).status_code == 405

    settings.MERCADOPAGO_ACCESS_TOKEN = ""
    assert notify(client).status_code == 404


def test_the_webhook_does_not_need_a_csrf_token(order, mercado_pago):
    will_read(mercado_pago, order, payment(order))

    assert notify(Client(enforce_csrf_checks=True)).status_code == 200


def return_url(order):
    return reverse("payments:return", args=[order.id])


def test_the_return_page_never_trusts_the_query_string(client, order, mercado_pago):
    will_read(mercado_pago, order, status="created")

    response = client.get(return_url(order), {"status": "approved", "order_id": OTHER_REFERENCE})

    order.refresh_from_db()
    assert response.url == order.get_absolute_url()
    assert order.status == Order.Status.AWAITING_PAYMENT


def test_the_return_page_confirms_a_payment_before_the_webhook(client, order, mercado_pago):
    will_read(mercado_pago, order, payment(order))

    client.get(return_url(order))

    order.refresh_from_db()
    assert order.status == Order.Status.PAID


def test_the_return_page_works_while_the_provider_is_down(client, order, mercado_pago):
    mercado_pago.get(f"{ORDERS_URL}/{REFERENCE}", body=requests.Timeout())

    assert client.get(return_url(order)).url == order.get_absolute_url()


def test_a_checkout_that_belongs_to_another_order_is_flagged(client, order, mercado_pago):
    will_read(mercado_pago, order, payment(order), external_reference=str(uuid4()))

    client.get(return_url(order))

    order.refresh_from_db()
    assert (order.status, order.needs_attention) == (Order.Status.AWAITING_PAYMENT, True)


def test_reconcile_finds_the_payment_of_a_lost_webhook(order, mercado_pago, capsys):
    will_read(mercado_pago, order, payment(order))

    call_command("reconcile_payments")
    call_command("reconcile_payments")

    order.refresh_from_db()
    assert order.status == Order.Status.PAID
    assert capsys.readouterr().out.splitlines() == ["Checked 1, failed 0.", "Checked 0, failed 0."]


def test_reconcile_skips_old_orders_and_survives_failures(order, mercado_pago, capsys):
    mercado_pago.get(f"{ORDERS_URL}/{REFERENCE}", body=requests.Timeout())
    call_command("reconcile_payments")
    Checkout.objects.update(created_at=timezone.now() - timedelta(days=3))
    call_command("reconcile_payments")

    assert capsys.readouterr().out.splitlines() == ["Checked 0, failed 1.", "Checked 0, failed 0."]


def test_reconcile_does_nothing_without_a_token(settings, order, mercado_pago):
    settings.MERCADOPAGO_ACCESS_TOKEN = ""

    call_command("reconcile_payments")

    assert len(mercado_pago.calls) == 0
