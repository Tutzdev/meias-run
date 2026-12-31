from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.orders.models import Order
from apps.payments.models import Payment
from apps.store.models import MeetingPoint
from tests.support.factories import make_order, make_variant, open_store

pytestmark = pytest.mark.django_db

Status = Order.Status
LIST_URL = reverse("panel:orders")


def codes_in(response):
    return {order.code for order in response.context["page"]}


def act(client, name, order):
    return client.post(reverse(f"panel:{name}", args=[order.id]), follow=True)


def open_detail(client, order):
    return client.get(reverse("panel:order_detail", args=[order.id])).content.decode()


@pytest.mark.parametrize(
    ("tab", "expected"),
    [
        ("resolver", {Status.PLACED, Status.PAID}),
        ("aguardando", {Status.AWAITING_PAYMENT}),
        ("entregues", {Status.DELIVERED}),
        ("cancelados", {Status.CANCELLED, Status.EXPIRED}),
    ],
)
def test_each_tab_shows_its_own_orders(admin_client, tab, expected):
    orders = {status: make_order(status=status) for status in Status}

    response = admin_client.get(LIST_URL, {"situacao": tab})

    assert codes_in(response) == {orders[status].code for status in expected}


def test_an_order_that_needs_attention_comes_first_whatever_its_status(admin_client):
    flagged = make_order(status=Status.CANCELLED, needs_attention=True)
    make_order()

    response = admin_client.get(LIST_URL)

    assert response.context["page"][0] == flagged


@pytest.mark.parametrize("text", ["{code}", "#{code}", "jose", "JOSÉ da", "(24) 97777-1234", "7777-1234"])
def test_search_finds_by_code_name_or_phone_in_any_status(admin_client, text):
    wanted = make_order(
        status=Status.DELIVERED,
        customer_name="José da Silva",
        customer_phone="5524977771234",
    )
    make_order()

    response = admin_client.get(LIST_URL, {"busca": text.format(code=wanted.code)})

    assert codes_in(response) == {wanted.code}


def test_the_list_is_paginated_and_the_number_of_queries_does_not_grow(admin_client, django_assert_max_num_queries):
    variant = make_variant()
    point = MeetingPoint.objects.create(name="Vila Santa Cecília")
    open_store()

    for _ in range(25):
        make_order(variant, meeting_point=point)

    with django_assert_max_num_queries(8):
        first = admin_client.get(LIST_URL)

    second = admin_client.get(LIST_URL, {"pagina": 2})
    assert len(first.context["page"]) == 20
    assert len(second.context["page"]) == 5


def test_the_detail_shows_what_the_owner_needs(admin_client):
    order = make_order(
        customer_note="Pode ser depois das 18h",
        meeting_point=MeetingPoint.objects.create(name="Praça Brasil", details="Sábado de manhã"),
        location_note="Perto do banco",
        needs_attention=True,
        attention_reason="O valor pago não bate.",
    )
    Payment.objects.create(
        order=order,
        provider_payment_id="123456",
        status=Payment.Status.APPROVED,
        amount=Decimal("19.90"),
    )

    page = open_detail(admin_client, order)

    for text in ["18h", "Praça Brasil", "Perto do banco", "não bate", "123456", "R$ 19,90", "(24) 98888-7777"]:
        assert text in page
    assert "https://wa.me/5524988887777" in page


def test_the_customer_text_is_escaped(admin_client):
    order = make_order(customer_name="<script>alert(1)</script>")

    assert "<script>alert" not in open_detail(admin_client, order)


def test_marking_as_paid_and_delivered(admin_client):
    order = make_order()

    act(admin_client, "order_paid", order)
    order.refresh_from_db()
    assert order.status == Status.PAID

    act(admin_client, "order_delivered", order)
    order.refresh_from_db()
    assert order.status == Status.DELIVERED


def test_an_online_order_cannot_be_marked_as_paid_by_hand(admin_client):
    order = make_order(status=Status.AWAITING_PAYMENT, payment_method=Order.PaymentMethod.ONLINE)

    assert "Marcar como pago" not in open_detail(admin_client, order)
    assert act(admin_client, "order_paid", order).status_code == 404

    order.refresh_from_db()
    assert order.status == Status.AWAITING_PAYMENT


def test_cancelling_returns_the_stock_once(admin_client):
    variant = make_variant(stock=3)
    order = make_order(variant, quantity=2)

    act(admin_client, "order_cancel", order)
    second_try = act(admin_client, "order_cancel", order)

    order.refresh_from_db()
    variant.refresh_from_db()
    assert order.status == Status.CANCELLED
    assert variant.stock == 5
    assert "a situação do pedido mudou" in second_try.content.decode()


def test_an_impossible_change_explains_itself(admin_client):
    order = make_order(status=Status.EXPIRED)

    response = act(admin_client, "order_delivered", order)

    assert response.status_code == 200
    assert "a situação do pedido mudou" in response.content.decode()


def test_resolving_clears_the_attention_flag(admin_client):
    order = make_order(needs_attention=True, attention_reason="Confira")

    act(admin_client, "order_resolve", order)

    order.refresh_from_db()
    assert not order.needs_attention
    assert order.attention_reason == ""


def test_confirming_the_arrangement_stops_the_reservation_from_ending(admin_client):
    order = make_order(reserved_until=timezone.now() + timedelta(hours=2))
    assert "Já combinei a entrega" in open_detail(admin_client, order)

    act(admin_client, "order_confirm", order)

    order.refresh_from_db()
    assert order.reserved_until is None
    assert "Já combinei a entrega" not in open_detail(admin_client, order)


def test_a_finished_order_can_lose_the_customer_data(admin_client):
    order = make_order(status=Status.DELIVERED, customer_note="Casa azul", location_note="Retiro")
    assert "Apagar dados do cliente" in open_detail(admin_client, order)

    act(admin_client, "order_anonymize", order)

    page = open_detail(admin_client, order)
    for text in ["Ana Souza", "98888", "Casa azul", "Retiro", "Chamar no WhatsApp", "Apagar dados do cliente"]:
        assert text not in page


def test_an_open_order_keeps_the_customer_data(admin_client):
    order = make_order()
    assert "Apagar dados do cliente" not in open_detail(admin_client, order)

    act(admin_client, "order_anonymize", order)

    order.refresh_from_db()
    assert order.customer_name == "Ana Souza"
