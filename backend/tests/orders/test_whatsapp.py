from datetime import datetime
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest
from django.utils import timezone

from apps.orders.models import Order
from apps.orders.services.whatsapp import contact_link, customer_link, owner_link
from apps.store.models import MeetingPoint
from tests.support.factories import make_order, make_product, make_variant

pytestmark = pytest.mark.django_db

PAID_AT = timezone.make_aware(datetime(2027, 1, 4, 10, 0))


def read(link):
    parts = urlsplit(link)
    query = parse_qs(parts.query, strict_parsing=True)

    assert (parts.scheme, parts.netloc, parts.fragment) == ("https", "wa.me", "")
    assert list(query) == ["text"]
    return parts.path.removeprefix("/"), query["text"][0]


def test_the_owner_receives_the_whole_order(settings):
    settings.SITE_URL = "https://loja.example.com"
    product = make_product(name="Raia", price=Decimal("1024.90"))
    order = make_order(
        make_variant(product=product, name="Branca com azul"),
        quantity=2,
        meeting_point=MeetingPoint.objects.create(name="Praça Brasil"),
        location_note="Perto do mercado",
        customer_note="Pode ser à noite?",
    )

    phone, text = read(owner_link(order))

    assert phone == "5524900000000"
    assert text == (
        "Oi! Fiz um pedido no site da Meias Run.\n"
        "\n"
        f"*Pedido {order.code}*\n"
        "2x Raia, Branca com azul, 39 ao 43: R$ 2.049,80\n"
        "*Total: R$ 2.049,80*\n"
        "\n"
        "Nome: Ana Souza\n"
        "Recebimento: entrega em local combinado (Praça Brasil, Perto do mercado)\n"
        "Pagamento: a combinar\n"
        "Observação: Pode ser à noite?\n"
        "\n"
        f"Acompanhar o pedido: https://loja.example.com/pedido/{order.id}/"
    )


def test_special_characters_and_line_breaks_survive_the_link():
    note = "Meia p/ João & Zé #1 100% + 1?\nLigue às 10h = ok"

    _, text = read(owner_link(make_order(customer_name="Zé & Cia", customer_note=note)))

    assert note in text
    assert "Nome: Zé & Cia" in text


def test_pickup_is_stated_in_the_message():
    _, text = read(owner_link(make_order(fulfillment=Order.Fulfillment.PICKUP)))

    assert "Recebimento: vou buscar com o vendedor" in text


@pytest.mark.parametrize(
    ("method", "paid_at", "expected"),
    [
        (Order.PaymentMethod.ONLINE, PAID_AT, "Pagamento confirmado pelo site. Confira no painel."),
        (Order.PaymentMethod.ONLINE, None, "Pagamento: pelo site, ainda não confirmado"),
        (Order.PaymentMethod.ARRANGED, PAID_AT, "Pagamento: já feito ao vendedor"),
        (Order.PaymentMethod.ARRANGED, None, "Pagamento: a combinar"),
    ],
)
def test_the_payment_state_is_stated_in_the_message(method, paid_at, expected):
    _, text = read(owner_link(make_order(payment_method=method, paid_at=paid_at)))

    assert expected in text.splitlines()


def test_a_very_long_order_is_shortened_so_the_link_still_opens():
    order = make_order()

    for number in range(30):
        order.items.create(product_name=f"Meia {number}", color_name="Azul", size="39-43", unit_price=10, quantity=1)

    _, text = read(owner_link(order))

    assert "E mais 11 no link do pedido." in text


def test_the_customer_is_greeted_by_name_with_the_order_code():
    order = make_order(customer_name="João Pedro")

    phone, text = read(customer_link(order))

    assert phone == "5524988887777"
    assert text.startswith("Oi, João!")
    assert order.code in text


def test_the_contact_link_goes_to_the_owner():
    assert read(contact_link()) == ("5524900000000", "Oi! Vim pelo site da Meias Run.")
