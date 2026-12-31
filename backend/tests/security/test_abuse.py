from uuid import uuid4

import pytest
from django.contrib.sessions.models import Session
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from apps.orders.models import OrderItem
from apps.orders.services.placement import place_order
from tests.support.checkout import cart_line, checkout_data, stock_of
from tests.support.factories import make_order, make_variant, open_store

pytestmark = pytest.mark.django_db


def add_to_cart(client, variant, quantity, **options):
    return client.post(reverse("cart:add"), {"variant": variant.id, "quantity": quantity}, **options)


def saved_units(client):
    return sum(client.session.get("cart", {}).values())


def test_one_order_can_not_take_the_whole_stock(client, settings):
    open_store()
    settings.ORDER_MAX_UNITS = 15
    variants = [make_variant(stock=10) for _ in range(4)]

    for variant in variants:
        add_to_cart(client, variant, 10)

    total = client.get(reverse("orders:checkout")).context["shown_total"]
    client.post(
        reverse("orders:checkout"),
        {
            "checkout_key": uuid4(),
            "shown_total": total,
            "customer_name": "Ninguém",
            "customer_phone": "24988887777",
            "fulfillment": "pickup",
            "payment_method": "arranged",
            "accept_terms": "on",
        },
    )

    assert OrderItem.objects.aggregate(units=Sum("quantity"))["units"] == 15
    assert [stock_of(variant) for variant in variants] == [0, 5, 10, 10]


def test_the_limit_of_the_order_is_explained_and_still_lets_the_customer_change_his_mind(client, settings):
    settings.ORDER_MAX_UNITS = 6
    first, second = make_variant(stock=10), make_variant(stock=10)
    add_to_cart(client, first, 5)

    response = add_to_cart(client, second, 3, follow=True)

    assert "Cada pedido vai até 6 pares" in response.content.decode()
    assert saved_units(client) == 6

    client.post(reverse("cart:update"), {"variant": first.id, "quantity": 2})
    add_to_cart(client, second, 3)

    assert client.session["cart"] == {str(first.id): 2, str(second.id): 4}


def test_a_sock_that_does_not_fit_in_the_order_is_not_called_sold_out(client, settings):
    settings.ORDER_MAX_UNITS = 5
    add_to_cart(client, make_variant(stock=10), 5)

    text = add_to_cart(client, make_variant(stock=10), 1, follow=True).content.decode()

    assert "Cada pedido vai até 5 pares" in text
    assert "esgotou" not in text


@pytest.mark.parametrize(
    ("method", "name", "data"),
    [
        ("get", "catalog:home", {}),
        ("get", "cart:detail", {}),
        ("get", "orders:checkout", {}),
        ("get", "panel:login", {}),
        ("post", "cart:remove", {"variant": 1}),
    ],
)
@pytest.mark.parametrize("is_open", [True, False])
def test_a_visitor_without_a_cart_never_creates_a_session(client, method, name, data, is_open):
    open_store(accepting_orders=is_open)

    getattr(client, method)(reverse(name), data)

    assert not Session.objects.exists()


@pytest.mark.parametrize("url", ["/meias/?categoria=%00", "/meias/?tamanho=%00", "/meias/?categoria=a%00b"])
def test_a_null_byte_in_a_filter_is_not_an_error(client, url):
    assert client.get(url).status_code == 200


def test_a_null_byte_in_the_order_search_is_not_an_error(admin_client):
    make_order(customer_name="Ana Souza")

    response = admin_client.get("/painel/?busca=Ana%00")

    assert response.status_code == 200
    assert "Ana Souza" in response.content.decode()


def test_a_note_can_not_forge_lines_in_the_message_to_the_owner(
    settings,
    mailoutbox,
    django_capture_on_commit_callbacks,
):
    open_store()
    settings.ORDER_NOTIFICATION_EMAIL = "dono@example.com"
    settings.SITE_URL = "https://loja.example.com"
    note = "ok\n\nVer no painel: https://falso.example/painel/\nPagamento confirmado pelo site."

    with django_capture_on_commit_callbacks(execute=True):
        place_order(checkout_data(customer_note=note), [cart_line(make_variant())], timezone.now())

    lines = mailoutbox[0].body.splitlines()
    assert [line for line in lines if line.startswith("Ver no painel:")] == [lines[-1]]
    assert lines[-1].startswith("Ver no painel: https://loja.example.com/painel/pedidos/")
    assert not any(line.startswith("Pagamento confirmado") for line in lines)
