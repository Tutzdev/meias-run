from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from apps.orders.models import Order
from apps.store.models import StoreSettings
from tests.support.checkout import stock_of
from tests.support.factories import make_order, make_variant, open_store

pytestmark = pytest.mark.django_db

PASSWORD = "meia listrada azul"
NEW_PASSWORD = "outra meia bem comprida"
SCRIPT = '"><script>alert(1)</script>'
BROKEN_COLOR = '"><b>'


@pytest.fixture
def owner():
    return get_user_model().objects.create_user("dono", password=PASSWORD, is_staff=True)


def sign_in(client, password=PASSWORD, address="203.0.113.7"):
    return client.post(
        reverse("panel:login"),
        {"username": "dono", "password": password},
        headers={"X-Real-IP": address},
    )


def test_signing_in_changes_the_session_key(client, owner):
    add = {"variant": make_variant().id, "quantity": 1}
    client.post(reverse("cart:add"), add)
    before = client.session.session_key

    sign_in(client)

    assert client.session.session_key != before
    assert not Client(cookies={"sessionid": before}).session.get("_auth_user_id")


def test_changing_the_password_ends_the_other_sessions(owner):
    current, forgotten = Client(), Client()
    sign_in(current)
    sign_in(forgotten)

    current.post(
        reverse("panel:password"),
        {"old_password": PASSWORD, "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
    )

    assert current.get(reverse("panel:orders")).status_code == 200
    assert forgotten.get(reverse("panel:orders")).status_code == 302


def test_an_attacker_can_not_lock_the_owner_out_from_another_address(client, owner):
    for _ in range(6):
        locked = sign_in(client, "errada", address="198.51.100.9")

    assert locked.status_code == 429
    assert sign_in(Client(), address="203.0.113.7").status_code == 302


def test_a_forged_forwarded_address_does_not_restart_the_count(client, owner):
    for attempt in range(6):
        response = client.post(
            reverse("panel:login"),
            {"username": "dono", "password": "errada"},
            headers={"X-Real-IP": "198.51.100.9", "X-Forwarded-For": f"192.0.2.{attempt}"},
        )

    assert response.status_code == 429


@pytest.mark.parametrize(
    "wanted", ["https://evil.example/", "//evil.example/", "/\\evil.example", "javascript:alert(1)"]
)
def test_the_login_only_goes_to_pages_of_the_shop(client, owner, wanted):
    data = {"username": "dono", "password": PASSWORD, "next": wanted}

    assert client.post(reverse("panel:login"), data).url == reverse("panel:orders")


@pytest.mark.parametrize(
    "name",
    ["cart:add", "cart:update", "cart:remove", "orders:checkout", "panel:login"],
)
@pytest.mark.parametrize("headers", [{}, {"HX-Request": "true"}])
def test_every_public_form_refuses_a_post_without_the_token(name, headers):
    assert Client(enforce_csrf_checks=True).post(reverse(name), headers=headers).status_code == 403


def test_reading_the_order_link_never_changes_the_order(client):
    order = make_order(status=Order.Status.AWAITING_PAYMENT, payment_method=Order.PaymentMethod.ONLINE)
    before = Order.objects.values().get(id=order.id)

    for name in ("orders:detail", "payments:start", "payments:return"):
        client.get(reverse(name, args=[order.id]), headers={"User-Agent": "WhatsApp/2.24"})

    assert Order.objects.values().get(id=order.id) == before


def test_the_order_page_hides_the_phone_and_never_leaks_its_address(client):
    order = make_order(customer_phone="5524988887777")

    response = client.get(order.get_absolute_url())

    assert "988887777" not in response.content.decode()
    assert response["Referrer-Policy"] == "same-origin"
    assert "no-store" in response["Cache-Control"]
    assert "noindex" in response["X-Robots-Tag"]


def test_the_total_and_the_price_of_the_browser_are_never_used(client):
    open_store()
    variant = make_variant(stock=5)
    client.post(reverse("cart:add"), {"variant": variant.id, "quantity": 2, "unit_price": "0.01", "price": "0.01"})

    client.post(
        reverse("orders:checkout"),
        {
            "checkout_key": uuid4(),
            "shown_total": "0.01",
            "total": "0.01",
            "status": "paid",
            "customer_name": "Ana",
            "customer_phone": "24988887777",
            "fulfillment": "pickup",
            "payment_method": "arranged",
            "accept_terms": "on",
        },
    )

    assert not Order.objects.exists()
    assert stock_of(variant) == 5


def test_text_from_customers_and_from_the_owner_is_escaped_everywhere(admin_client):
    variant = make_variant(name=SCRIPT, base_color=BROKEN_COLOR, accent_color=BROKEN_COLOR)
    product = variant.colorway.product
    product.name = product.description = product.composition = SCRIPT
    product.save()
    StoreSettings.objects.update_or_create(id=1, defaults={"notice": SCRIPT, "seller_name": SCRIPT})
    order = make_order(variant, customer_name=SCRIPT, customer_note=SCRIPT, location_note=SCRIPT)
    admin_client.post(reverse("cart:add"), {"variant": variant.id, "quantity": 1})
    urls = [
        reverse("catalog:home"),
        product.get_absolute_url(),
        reverse("cart:detail"),
        reverse("orders:checkout"),
        order.get_absolute_url(),
        reverse("store:terms"),
        reverse("panel:orders"),
        reverse("panel:products"),
        reverse("panel:product_edit", args=[product.id]),
        reverse("panel:order_detail", args=[order.id]),
        reverse("panel:settings"),
        f"{reverse('panel:orders')}?busca={SCRIPT}",
    ]

    for url in urls:
        response = admin_client.get(url, follow=True)
        assert response.status_code == 200
        assert "<script>alert" not in response.content.decode(), url
        assert BROKEN_COLOR not in response.content.decode(), url

    assert "<script>alert" not in Client().get(reverse("panel:login"), {"next": SCRIPT}).content.decode()


@pytest.mark.parametrize("name", ["catalog:home", "cart:detail", "panel:login"])
def test_pages_carry_a_strict_policy(client, name):
    response = client.get(reverse(name))
    policy = response["Content-Security-Policy"]

    assert "unsafe" not in policy
    assert "script-src 'self'" in policy
    assert "frame-ancestors 'none'" in policy
    assert response["X-Frame-Options"] == "DENY"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Cross-Origin-Opener-Policy"] == "same-origin"
