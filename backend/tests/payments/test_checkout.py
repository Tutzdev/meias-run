import json
from datetime import timedelta
from decimal import Decimal
from threading import Barrier, Thread

import pytest
import requests
import responses
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.orders.models import Order
from apps.payments.models import Checkout, Payment
from apps.payments.services.checkout import OrderNotPayable, PayerEmailRequired, start_checkout
from apps.payments.services.gateway import GatewayRejected, GatewayUnavailable, InvalidGatewayResponse
from apps.payments.services.mercadopago import ORDERS_URL
from tests.support.factories import make_order

EMAIL = "ana@example.com"
REFERENCE = "ORDTST01KS5AJ6HTK2HRQ3XJ3C2JCKP9"
OTHER_REFERENCE = "ORDTST01KS5AJ6HTK2HRQ3XJ3C2JCKP0"

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def mercado_pago(settings):
    settings.MERCADOPAGO_ENABLED = True
    settings.MERCADOPAGO_ACCESS_TOKEN = "fake-token"
    settings.MERCADOPAGO_LIVE_MODE = False
    settings.SITE_URL = "https://meias.example"

    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


def checkout_url(reference=REFERENCE):
    return f"https://www.mercadopago.com.br/checkout/v1/redirect?order_id={reference}"


def online_order(**overrides):
    values = {
        "status": Order.Status.AWAITING_PAYMENT,
        "payment_method": Order.PaymentMethod.ONLINE,
        "reserved_until": timezone.now() + timedelta(minutes=20, seconds=30),
    }
    return make_order(**(values | overrides))


def will_create(mock, reference=REFERENCE, url=None):
    mock.post(ORDERS_URL, status=201, json={"id": reference, "checkout_url": url or checkout_url(reference)})


def will_read(mock, order, status, payments=(), reference=REFERENCE):
    mock.get(
        f"{ORDERS_URL}/{reference}",
        json={
            "id": reference,
            "status": status,
            "external_reference": str(order.id),
            "total_amount": f"{order.total}",
            "currency": "BRL",
            "transactions": {"payments": list(payments)},
        },
    )


def test_sends_the_whole_order_with_the_deadline_of_the_reservation(mercado_pago):
    order = online_order(quantity=2)
    will_create(mercado_pago)

    assert start_checkout(order, EMAIL) == checkout_url()

    request = mercado_pago.calls[0].request
    payload = json.loads(request.body)
    item = order.items.get()
    return_url = f"https://meias.example/pagamento/{order.id}/retorno/"
    assert request.headers["Authorization"] == "Bearer fake-token"
    assert request.headers["X-Idempotency-Key"]
    assert payload == {
        "type": "online",
        "processing_mode": "manual",
        "capture_mode": "automatic_async",
        "external_reference": str(order.id),
        "description": f"Pedido {order.code}",
        "total_amount": "39.80",
        "expiration_time": "PT20M",
        "payer": {"email": EMAIL},
        "items": [
            {
                "title": f"{item.product_name}, {item.color_name}, {item.size}",
                "quantity": 2,
                "unit_price": "19.90",
            }
        ],
        "config": {
            "statement_descriptor": "MEIAS RUN",
            "default_payment_due_date": "PT30M",
            "online": {
                "success_url": return_url,
                "pending_url": return_url,
                "failure_url": return_url,
                "auto_return": "approved",
            },
            "payment_method": {"not_allowed_types": ["ticket"], "max_installments": 1},
        },
    }


def test_reuses_the_open_checkout_without_asking_the_email_again(mercado_pago):
    order = online_order()
    will_create(mercado_pago)
    will_read(mercado_pago, order, "created")

    first = start_checkout(order, EMAIL)
    second = start_checkout(order)

    assert first == second
    assert Checkout.objects.count() == 1
    assert [call.request.method for call in mercado_pago.calls] == ["POST", "GET"]


@pytest.mark.parametrize("status", ["failed", "canceled", "expired"])
def test_replaces_a_checkout_the_provider_closed(mercado_pago, status):
    order = online_order()
    Checkout.objects.create(order=order, provider_reference=REFERENCE, redirect_url=checkout_url())
    will_read(mercado_pago, order, status)
    will_create(mercado_pago, OTHER_REFERENCE)

    assert start_checkout(order, EMAIL) == checkout_url(OTHER_REFERENCE)
    assert Checkout.objects.get().provider_reference == OTHER_REFERENCE


def test_a_checkout_that_was_already_paid_confirms_the_order_instead_of_charging_again(mercado_pago):
    order = online_order()
    Checkout.objects.create(order=order, provider_reference=REFERENCE, redirect_url=checkout_url())
    paid = {
        "id": "PAY01J67CQQH5904WDBVZEM4JMEP3",
        "amount": f"{order.total}",
        "paid_amount": f"{order.total}",
        "status": "processed",
        "status_detail": "accredited",
        "payment_method": {"id": "pix", "type": "bank_transfer"},
    }
    will_read(mercado_pago, order, "processed", [paid])

    with pytest.raises(OrderNotPayable):
        start_checkout(order, EMAIL)

    order.refresh_from_db()
    assert order.status == Order.Status.PAID
    assert Payment.objects.get().method == "Pix"


def test_a_new_checkout_needs_the_payer_email():
    with pytest.raises(PayerEmailRequired):
        start_checkout(online_order())


@pytest.mark.parametrize(
    "overrides",
    [
        {"payment_method": Order.PaymentMethod.ARRANGED},
        {"status": Order.Status.PAID},
        {"status": Order.Status.CANCELLED},
        {"status": Order.Status.EXPIRED},
        {"reserved_until": None},
        {"reserved_until": timezone.now() - timedelta(minutes=1)},
        {"reserved_until": timezone.now() + timedelta(seconds=50)},
    ],
)
def test_only_an_online_order_with_a_valid_reservation_can_be_paid(mercado_pago, overrides):
    with pytest.raises(OrderNotPayable):
        start_checkout(online_order(**overrides), EMAIL)

    assert len(mercado_pago.calls) == 0


@pytest.mark.parametrize("url", ["https://mercadopago.com.br.evil.example/pay", "http://www.mercadopago.com.br/pay"])
def test_refuses_a_payment_page_outside_mercado_pago(mercado_pago, url):
    will_create(mercado_pago, url=url)

    with pytest.raises(InvalidGatewayResponse):
        start_checkout(online_order(), EMAIL)

    assert not Checkout.objects.exists()


def test_refuses_a_token_from_another_environment_before_anyone_pays(mercado_pago):
    will_create(mercado_pago, "ORD01KS5AJ6HTK2HRQ3XJ3C2JCKP9")

    with pytest.raises(GatewayRejected):
        start_checkout(online_order(), EMAIL)

    assert not Checkout.objects.exists()


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        ({"body": requests.Timeout("Bearer fake-token")}, GatewayUnavailable),
        ({"status": 503}, GatewayUnavailable),
        ({"status": 429}, GatewayUnavailable),
        ({"status": 400, "json": {"errors": [{"code": "property_value", "message": EMAIL}]}}, GatewayRejected),
        ({"status": 201, "body": "<html>"}, InvalidGatewayResponse),
        ({"status": 201, "json": []}, InvalidGatewayResponse),
    ],
)
def test_provider_failures_never_leak_the_token_or_the_email(mercado_pago, caplog, failure, expected):
    mercado_pago.post(ORDERS_URL, **failure)

    with pytest.raises(expected) as error:
        start_checkout(online_order(), EMAIL)

    for text in (caplog.text, str(error.value)):
        assert "fake-token" not in text
        assert EMAIL not in text


@pytest.mark.django_db(transaction=True)
def test_two_clicks_at_once_open_the_same_payment_page(mercado_pago):
    order = online_order()
    barrier = Barrier(2, timeout=5)
    references = [REFERENCE, OTHER_REFERENCE]
    urls = []

    def create(request):
        barrier.wait()
        reference = references.pop()
        return 201, {}, json.dumps({"id": reference, "checkout_url": checkout_url(reference)})

    def click():
        try:
            urls.append(start_checkout(order, EMAIL))
        finally:
            connection.close()

    mercado_pago.add_callback(responses.POST, ORDERS_URL, create)
    threads = [Thread(target=click) for _ in range(2)]

    for thread in threads:
        thread.start()

    for thread in threads:
        thread.join()

    assert len(urls) == 2
    assert set(urls) == {Checkout.objects.get(order=order).redirect_url}


def start_url(order):
    return reverse("payments:start", args=[order.id])


def test_start_asks_for_the_email_and_then_goes_to_mercado_pago(client, mercado_pago):
    order = online_order()
    will_create(mercado_pago)

    page = client.get(start_url(order))
    without_email = client.post(start_url(order))
    invalid = client.post(start_url(order), {"email": "ana"})
    accepted = client.post(start_url(order), {"email": EMAIL})

    assert 'name="email"' in page.content.decode()
    assert 'name="email"' in without_email.content.decode()
    assert "Confira o e-mail" in invalid.content.decode()
    assert (accepted.status_code, accepted.url) == (302, checkout_url())


def test_start_goes_back_to_the_order_when_the_provider_fails(client, mercado_pago):
    order = online_order()
    mercado_pago.post(ORDERS_URL, body=requests.Timeout())

    response = client.post(start_url(order), {"email": EMAIL})

    assert response.url == order.get_absolute_url()
    assert "Não deu para abrir o Mercado Pago" in message_of(response)


@pytest.mark.parametrize("method", ["get", "post"])
def test_start_goes_back_to_the_order_when_payment_is_off(client, settings, method):
    settings.MERCADOPAGO_ENABLED = False
    order = online_order()

    response = getattr(client, method)(start_url(order), {"email": EMAIL})

    assert response.url == order.get_absolute_url()
    assert "desligado" in message_of(response)


def test_start_goes_back_to_an_order_that_is_already_paid(client):
    order = online_order(status=Order.Status.PAID, total=Decimal("19.90"))

    assert client.get(start_url(order)).url == order.get_absolute_url()


def message_of(response):
    return str(next(iter(response.wsgi_request._messages)))
