import pytest
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from apps.catalog.models import Variant
from apps.orders.models import Order
from apps.panel.services.stock import StockEdit, apply_edits, reserved_units
from tests.support.factories import make_order, make_variant

pytestmark = pytest.mark.django_db

HTMX = {"HX-Request": "true"}


def sell(variant, quantity):
    Variant.objects.filter(id=variant.id).update(stock=F("stock") - quantity)


def test_an_edit_applies_the_difference():
    variant = make_variant(stock=5)

    surprises = apply_edits([StockEdit(variant.id, shown=5, wanted=8)])

    variant.refresh_from_db()
    assert variant.stock == 8
    assert surprises == []


def test_a_sale_during_the_edit_is_not_erased():
    variant = make_variant(stock=5)
    sell(variant, 2)

    surprise = apply_edits([StockEdit(variant.id, shown=5, wanted=8)])[0]

    variant.refresh_from_db()
    assert variant.stock == 6
    assert (surprise.shown, surprise.found, surprise.current) == (5, 3, 6)
    assert "mudou de 5 para 3" in str(surprise)


def test_stock_never_goes_below_zero():
    variant = make_variant(stock=5)
    sell(variant, 4)

    apply_edits([StockEdit(variant.id, shown=5, wanted=1)])

    variant.refresh_from_db()
    assert variant.stock == 0


def test_an_untouched_number_changes_nothing():
    variant = make_variant(stock=5)
    sell(variant, 2)

    assert apply_edits([StockEdit(variant.id, shown=5, wanted=5)]) == []

    variant.refresh_from_db()
    assert variant.stock == 3


def test_only_socks_held_by_open_orders_count_as_reserved():
    variant = make_variant()
    make_order(variant, quantity=2)
    make_order(variant, quantity=1, status=Order.Status.PAID)
    make_order(variant, quantity=4, status=Order.Status.DELIVERED)
    make_order(variant, quantity=4, status=Order.Status.PAID, reserved_until=timezone.now())

    assert reserved_units([variant.id]) == {variant.id: 3}


def test_the_quick_editor_saves_and_warns_about_a_sale(admin_client):
    variant = make_variant(stock=5)
    url = reverse("panel:product_stock", args=[variant.colorway.product_id])
    assert f'name="stock_{variant.id}"' in admin_client.get(url, headers=HTMX).content.decode()
    sell(variant, 1)

    response = admin_client.post(url, {f"stock_{variant.id}": 7, f"shown_{variant.id}": 5}, headers=HTMX)

    variant.refresh_from_db()
    page = response.content.decode()
    assert variant.stock == 6
    assert "Estoque salvo" in page
    assert "mudou de 5 para 4" in page
    assert "6 pares" in page


@pytest.mark.parametrize("value", ["-1", "", "muitos", "10000"])
def test_the_quick_editor_refuses_a_bad_number(admin_client, value):
    variant = make_variant(stock=5)
    url = reverse("panel:product_stock", args=[variant.colorway.product_id])

    response = admin_client.post(url, {f"stock_{variant.id}": value, f"shown_{variant.id}": 5}, headers=HTMX)

    variant.refresh_from_db()
    assert variant.stock == 5
    assert "errorlist" in response.content.decode()


def test_the_quick_editor_cannot_touch_another_product(admin_client):
    mine, other = make_variant(stock=5), make_variant(stock=5)
    url = reverse("panel:product_stock", args=[mine.colorway.product_id])
    data = {f"stock_{mine.id}": 5, f"shown_{mine.id}": 5, f"stock_{other.id}": 99, f"shown_{other.id}": 5}

    admin_client.post(url, data, headers=HTMX)

    other.refresh_from_db()
    assert other.stock == 5
