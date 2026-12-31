from datetime import timedelta
from html import unescape
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.orders.models import Order
from apps.orders.services.whatsapp import owner_link
from tests.support.factories import make_order, make_product, make_variant

pytestmark = pytest.mark.django_db

Status = Order.Status
HTMX = {"HX-Request": "true"}


def page(client, order):
    return unescape(client.get(order.get_absolute_url()).content.decode())


def make_unpaid_order(minutes=30, **overrides):
    values = {
        "status": Status.AWAITING_PAYMENT,
        "payment_method": Order.PaymentMethod.ONLINE,
        "reserved_until": timezone.now() + timedelta(minutes=minutes),
    }
    return make_order(**(values | overrides))


def test_an_arranged_order_shows_the_items_and_the_whatsapp_button(client):
    raia = make_variant(product=make_product(name="Raia"))
    order = make_order(raia, quantity=2, reserved_until=timezone.now() + timedelta(days=2))

    content = page(client, order)

    assert "Pedido feito" in content
    assert order.code in content
    assert "2x Raia" in content
    assert "39,80" in content
    assert owner_link(order) in content
    assert 'target="_blank" rel="noopener"' in content
    assert "hx-trigger" not in content


def test_a_confirmed_arrangement_is_shown_and_still_leads_to_the_owner(client):
    order = make_order(reserved_until=None)

    content = page(client, order)

    assert "Entrega combinada" in content
    assert owner_link(order) in content


def test_an_unpaid_order_shows_the_pay_button_and_watches_the_status(client):
    order = make_unpaid_order()

    content = page(client, order)

    assert f'action="/pagamento/{order.id}/iniciar/"' in content
    assert f"{timezone.localtime(order.reserved_until):%H:%M}" in content
    assert "hx-trigger" in content
    assert "data-enviar" not in content


def test_an_unpaid_order_past_the_deadline_can_not_be_paid_from_the_page(client):
    content = page(client, make_unpaid_order(minutes=-1))

    assert "O prazo acabou" in content
    assert "/iniciar/" not in content
    assert "hx-trigger" not in content


def test_the_status_poll_answers_only_when_something_changed(client):
    order = make_unpaid_order()
    url = f"{order.get_absolute_url()}?etapa=paying"

    assert client.get(url, headers=HTMX).status_code == 204

    Order.objects.update(status=Status.PAID, paid_at=timezone.now(), reserved_until=None)
    response = client.get(url, headers=HTMX)
    content = response.content.decode()

    assert response.status_code == 200
    assert "<html" not in content
    assert "Pagamento confirmado" in content
    assert "para combinar o lugar e o dia" in content
    assert "data-enviar" in content
    assert "O pedido foi atualizado" in content


def test_a_paid_order_without_stock_tells_the_customer_the_truth(client):
    order = make_unpaid_order(status=Status.PAID, paid_at=timezone.now())

    assert "as meias podem ter acabado" in page(client, order)


@pytest.mark.parametrize(
    ("status", "title"),
    [
        (Status.DELIVERED, "Pedido entregue"),
        (Status.CANCELLED, "Pedido cancelado"),
        (Status.EXPIRED, "O prazo acabou"),
    ],
)
def test_a_finished_order_has_no_send_button(client, status, title):
    content = page(client, make_order(status=status))

    assert title in content
    assert "data-enviar" not in content


def test_the_order_page_is_private(client):
    for headers in ({}, HTMX):
        response = client.get(f"{make_unpaid_order().get_absolute_url()}?etapa=paying", headers=headers)

        assert "no-store" in response["Cache-Control"]
        assert response["X-Robots-Tag"] == "noindex, nofollow"
        assert response["Referrer-Policy"] == "same-origin"


def test_customer_text_is_escaped(client):
    order = make_order(customer_note="<script>alert(1)</script>")

    assert "<script>alert" not in client.get(order.get_absolute_url()).content.decode()


def test_an_unknown_order_is_not_found(client):
    assert client.get(f"/pedido/{uuid4()}/").status_code == 404
    assert client.get("/pedido/123/").status_code == 404


def test_the_order_page_does_not_accept_posts(client):
    assert client.post(make_order().get_absolute_url()).status_code == 405
