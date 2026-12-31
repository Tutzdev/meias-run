from unittest.mock import patch

import pytest
from django.utils import timezone

from apps.orders.models import Order
from apps.orders.services import lifecycle
from apps.orders.services.placement import place_order
from tests.support.checkout import cart_line, checkout_data
from tests.support.factories import make_order, make_variant, open_store

pytestmark = pytest.mark.django_db

NOW = timezone.now()


@pytest.fixture(autouse=True)
def owner_email(settings):
    open_store()
    settings.ORDER_NOTIFICATION_EMAIL = "dono@example.com"
    settings.SITE_URL = "https://loja.example.com"


def buy(**data):
    return place_order(checkout_data(**data), [cart_line(make_variant())], NOW)


def test_a_new_arranged_order_is_sent_to_the_owner(mailoutbox, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        order = buy()

    message = mailoutbox[0]
    assert message.to == ["dono@example.com"]
    assert message.subject == f"Novo pedido: {order.code}"
    assert "Ana Souza" in message.body
    assert f"https://loja.example.com/painel/pedidos/{order.id}/" in message.body


def test_an_online_order_is_announced_only_when_the_payment_is_approved(
    mailoutbox,
    django_capture_on_commit_callbacks,
):
    with django_capture_on_commit_callbacks(execute=True):
        order = buy(payment_method=Order.PaymentMethod.ONLINE)

    assert mailoutbox == []

    with django_capture_on_commit_callbacks(execute=True):
        lifecycle.mark_paid(order.id, NOW)
        lifecycle.mark_paid(order.id, NOW)

    assert [message.subject for message in mailoutbox] == [f"Pagamento aprovado: {order.code}"]


def test_the_owner_is_not_told_about_a_payment_he_recorded_himself(mailoutbox, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        lifecycle.mark_paid(make_order().id, NOW)

    assert mailoutbox == []


def test_no_address_means_no_message(settings, mailoutbox, django_capture_on_commit_callbacks):
    settings.ORDER_NOTIFICATION_EMAIL = ""

    with django_capture_on_commit_callbacks(execute=True):
        buy()

    assert mailoutbox == []


def test_a_mail_failure_is_logged_and_the_sale_stays(caplog, django_capture_on_commit_callbacks):
    with (
        patch("apps.orders.services.notifications.send_mail", side_effect=OSError("sem rede")),
        django_capture_on_commit_callbacks(execute=True),
    ):
        order = buy()

    assert Order.objects.filter(id=order.id).exists()
    assert "order_notification_failed" in caplog.text
