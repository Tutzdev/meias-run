import pytest
from django.test import Client
from django.urls import reverse

from tests.support.factories import make_product, make_variant, open_store

pytestmark = pytest.mark.django_db

HTMX = {"HX-Request": "true"}


def post(client, name, headers=None, **data):
    return client.post(reverse(f"cart:{name}"), data, headers=headers or {})


def cart_text(client):
    return client.get(reverse("cart:detail")).content.decode()


def saved_cart(client):
    return client.session.get("cart", {})


def test_adding_goes_to_the_cart_page_with_a_message(client):
    variant = make_variant()

    response = client.post(reverse("cart:add"), {"variant": variant.id, "quantity": 2}, follow=True)

    assert response.redirect_chain == [(reverse("cart:detail"), 302)]
    assert saved_cart(client) == {str(variant.id): 2}
    assert "está no carrinho" in response.content.decode()
    assert "39,80" in response.content.decode()


def test_quantity_is_limited_by_the_stock_and_the_customer_is_told(client):
    variant = make_variant(stock=2)

    response = client.post(reverse("cart:add"), {"variant": variant.id, "quantity": 9}, follow=True)

    assert saved_cart(client) == {str(variant.id): 2}
    assert "Só restam 2 pares" in response.content.decode()


def test_quantity_is_limited_per_item_and_the_customer_is_told(client, settings):
    settings.ORDER_MAX_UNITS_PER_ITEM = 3
    variant = make_variant(stock=50)
    post(client, "add", variant=variant.id, quantity=2)

    response = client.post(reverse("cart:add"), {"variant": variant.id, "quantity": 2}, follow=True)

    assert saved_cart(client) == {str(variant.id): 3}
    assert "o limite é de 3 pares" in response.content.decode()


def test_a_sold_out_variant_does_not_enter_the_cart(client):
    variant = make_variant(stock=0)

    response = client.post(reverse("cart:add"), {"variant": variant.id, "quantity": 1}, follow=True)

    assert saved_cart(client) == {}
    assert "esgotou" in response.content.decode()


def test_a_hidden_product_can_not_be_added(client):
    variant = make_variant(product=make_product(is_active=False))

    response = client.post(reverse("cart:add"), {"variant": variant.id, "quantity": 1}, follow=True)

    assert saved_cart(client) == {}
    assert "não está mais à venda" in response.content.decode()


@pytest.mark.parametrize("name", ["add", "update", "remove"])
@pytest.mark.parametrize(
    "data",
    [
        {},
        {"variant": "abc", "quantity": "1"},
        {"variant": "-1", "quantity": "-5"},
        {"variant": "9" * 40, "quantity": "9" * 40},
        {"variant": "9" * 5000, "quantity": "1"},
        {"variant": "1\x00", "quantity": "1.5"},
        {"variant": ["1", "2"], "quantity": ""},
        {"variant": "999999", "quantity": "1"},
    ],
)
def test_garbage_input_never_breaks_the_cart(client, name, data):
    assert post(client, name, **data).status_code == 302
    assert saved_cart(client) == {}


def test_a_huge_quantity_is_cut_to_the_stock(client):
    variant = make_variant(stock=2)

    post(client, "add", variant=variant.id, quantity="9" * 40)

    assert saved_cart(client) == {str(variant.id): 2}


@pytest.mark.parametrize("name", ["add", "update", "remove"])
def test_changes_need_a_post(client, name):
    assert client.get(reverse(f"cart:{name}")).status_code == 405


def test_changes_need_a_csrf_token():
    client = Client(enforce_csrf_checks=True)

    assert post(client, "add", variant=1, quantity=1).status_code == 403


def test_updating_to_zero_and_removing_take_the_line_out(client):
    first, second = make_variant(), make_variant()
    post(client, "add", variant=first.id, quantity=1)
    post(client, "add", variant=second.id, quantity=1)

    post(client, "update", variant=first.id, quantity=0)
    post(client, "remove", variant=second.id)

    assert saved_cart(client) == {}


def test_htmx_gets_the_new_cart_and_the_new_header_count(client):
    variant = make_variant()
    post(client, "add", variant=variant.id, quantity=1)

    response = post(client, "update", headers=HTMX, variant=variant.id, quantity=3)
    content = response.content.decode()

    assert response.status_code == 200
    assert "<html" not in content
    assert 'id="carrinho"' in content
    assert '<span id="carrinho-contador" hx-swap-oob="true">3</span>' in content
    assert response["HX-Trigger"] == "carrinho-mudou"


def test_the_cart_page_follows_a_stock_that_went_down(client):
    variant = make_variant(stock=5)
    post(client, "add", variant=variant.id, quantity=4)
    cart_text(client)
    variant.stock = 1
    variant.save()

    assert "Só resta 1 par" in cart_text(client)
    assert saved_cart(client) == {str(variant.id): 1}


def test_ids_over_a_thousand_are_not_formatted_in_the_forms(client):
    variant = make_variant()
    type(variant).objects.filter(id=variant.id).update(id=12345)
    post(client, "add", variant=12345, quantity=1)

    assert 'name="variant" value="12345"' in cart_text(client)


def test_a_closed_store_shows_the_cart_without_the_checkout_button(client):
    variant = make_variant()
    post(client, "add", variant=variant.id, quantity=1)

    assert reverse("orders:checkout") not in cart_text(client)

    open_store()
    assert reverse("orders:checkout") in cart_text(client)
