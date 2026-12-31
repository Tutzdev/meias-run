from decimal import Decimal
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.orders.models import Order
from apps.store.models import MeetingPoint
from tests.support.checkout import stock_of
from tests.support.factories import make_order, make_variant, open_store

pytestmark = pytest.mark.django_db

URL = "/pedido/finalizar/"


@pytest.fixture(autouse=True)
def store():
    return open_store()


@pytest.fixture
def variant():
    return make_variant(stock=5)


@pytest.fixture
def shopper(client, variant):
    client.post(reverse("cart:add"), {"variant": variant.id, "quantity": 2})
    return client


@pytest.fixture
def online_payment(settings):
    settings.MERCADOPAGO_ENABLED = True
    settings.MERCADOPAGO_ACCESS_TOKEN = "TEST-token"


def form_data(**overrides):
    values = {
        "checkout_key": str(uuid4()),
        "shown_total": "39.80",
        "customer_name": "  Ana   Souza ",
        "customer_phone": "(24) 98888-7777",
        "fulfillment": "meetup",
        "location_note": "Vila Santa Cecília",
        "payment_method": "arranged",
        "customer_note": "Depois das 18h",
        "accept_terms": "on",
    }
    return {key: value for key, value in (values | overrides).items() if value is not None}


def test_a_valid_checkout_places_the_order_and_empties_the_cart(shopper, variant):
    response = shopper.post(URL, form_data())

    order = Order.objects.get()
    assert response.url == f"/pedido/{order.id}/"
    assert (order.customer_name, order.customer_phone) == ("Ana Souza", "5524988887777")
    assert (order.status, order.total) == (Order.Status.PLACED, Decimal("39.80"))
    assert stock_of(variant) == 3
    assert shopper.session["cart"] == {}


def test_submitting_twice_goes_to_the_same_order(shopper):
    data = form_data()

    first = shopper.post(URL, data)
    second = shopper.post(URL, data)

    assert first.url == second.url
    assert Order.objects.count() == 1


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("customer_name", "   ", "Conte seu nome"),
        ("customer_phone", "24 3333-4444", "DDD e os 9 dígitos"),
        ("fulfillment", None, "Escolha como quer receber"),
        ("location_note", "", "Diga um bairro"),
        ("payment_method", None, "Escolha como quer pagar"),
        ("payment_method", "online", "não está disponível agora"),
        ("accept_terms", None, "aceite os termos de uso"),
    ],
)
def test_a_wrong_field_is_explained_and_nothing_is_sold(shopper, variant, field, value, message):
    response = shopper.post(URL, form_data(**{field: value}))

    assert response.status_code == 200
    assert message in response.content.decode()
    assert not Order.objects.exists()
    assert stock_of(variant) == 5


def test_pickup_ignores_what_was_typed_for_the_meetup(shopper):
    MeetingPoint.objects.create(name="Praça Brasil")

    shopper.post(URL, form_data(fulfillment="pickup", meeting_point="999", location_note="x" * 300))

    order = Order.objects.get()
    assert (order.meeting_point, order.location_note) == (None, "")


def test_a_meeting_point_replaces_the_neighbourhood(shopper):
    point = MeetingPoint.objects.create(name="Praça Brasil", details="sábado, 10h")

    assert "Praça Brasil (sábado, 10h)" in shopper.get(URL).content.decode()

    shopper.post(URL, form_data(meeting_point=point.id, location_note=""))
    assert Order.objects.get().meeting_point == point


def test_the_meeting_point_field_only_exists_with_active_points(shopper):
    MeetingPoint.objects.create(name="Praça Brasil", is_active=False)

    assert 'name="meeting_point"' not in shopper.get(URL).content.decode()


def test_online_payment_is_offered_only_when_it_is_configured(shopper, settings):
    assert 'value="online"' not in shopper.get(URL).content.decode()

    settings.MERCADOPAGO_ENABLED = True
    settings.MERCADOPAGO_ACCESS_TOKEN = ""
    assert 'value="online"' not in shopper.get(URL).content.decode()

    settings.MERCADOPAGO_ACCESS_TOKEN = "TEST-token"
    assert 'value="online"' in shopper.get(URL).content.decode()


def test_an_online_order_waits_for_the_payment(shopper, online_payment):
    response = shopper.post(URL, form_data(payment_method="online"), follow=True)

    order = Order.objects.get()
    assert order.status == Order.Status.AWAITING_PAYMENT
    assert reverse("payments:start", args=[order.id]) in response.content.decode()


def test_the_checkout_says_there_is_no_delivery_by_mail(shopper):
    content = shopper.get(URL).content.decode()

    assert "Não enviamos pelos Correios" in content
    assert reverse("store:terms") in content
    assert reverse("store:privacy") in content


def test_a_stock_that_ran_short_adjusts_the_cart_and_keeps_what_was_typed(shopper, variant):
    variant.stock = 1
    variant.save()

    response = shopper.post(URL, form_data())
    content = response.content.decode()

    assert "Só resta 1 par" in content
    assert "Vila Santa Cecília" in content
    assert 'name="shown_total" value="19.90"' in content
    assert not Order.objects.exists()


def test_a_cart_that_sold_out_goes_back_to_the_cart_page(shopper, variant):
    variant.stock = 0
    variant.save()

    response = shopper.post(URL, form_data(), follow=True)

    assert response.redirect_chain == [("/carrinho/", 302)]
    assert "esgotou" in response.content.decode()


def test_a_price_change_asks_for_a_new_confirmation(shopper, variant):
    product = variant.colorway.product
    product.price = Decimal("1025.00")
    product.save()

    content = shopper.post(URL, form_data()).content.decode()

    assert "O total do pedido mudou" in content
    assert 'name="shown_total" value="2050.00"' in content
    assert not Order.objects.exists()


def test_too_many_open_orders_are_explained(shopper, settings):
    settings.ORDER_MAX_OPEN_PER_PHONE = 1
    make_order()

    assert "já tem pedidos em aberto" in shopper.post(URL, form_data()).content.decode()


@pytest.mark.parametrize("field", ["checkout_key", "shown_total"])
@pytest.mark.parametrize("value", [None, "", "abc", "NaN", "\x00"])
def test_a_tampered_hidden_field_restarts_the_page(shopper, field, value):
    response = shopper.post(URL, form_data(**{field: value}))

    assert (response.status_code, response.url) == (302, URL)
    assert not Order.objects.exists()


def test_an_empty_cart_can_not_open_the_checkout(client):
    assert client.get(URL).url == "/carrinho/"
    assert client.post(URL, form_data()).url == "/carrinho/"
    assert client.post(URL, {}).url == URL


def test_a_closed_store_only_lets_staff_order(shopper, store):
    store.accepting_orders = False
    store.save()

    assert shopper.get(URL).url == "/carrinho/"
    assert shopper.post(URL, form_data()).url == "/carrinho/"
    assert not Order.objects.exists()

    staff = get_user_model().objects.create_user("dono", password="uma-senha-longa", is_staff=True)
    shopper.force_login(staff)
    assert shopper.get(URL).status_code == 200
    shopper.post(URL, form_data())
    assert Order.objects.count() == 1


def test_the_checkout_is_never_cached(shopper):
    assert "no-store" in shopper.get(URL)["Cache-Control"]
