import pytest
from django.urls import reverse

from apps.store.models import MeetingPoint, StoreSettings
from tests.support.factories import make_order, open_store

pytestmark = pytest.mark.django_db

SETTINGS_URL = reverse("panel:settings")
OPENING_URL = reverse("panel:shop_opening")
SELLER = {
    "seller_name": "Vendedor de Teste",
    "seller_document": "123.456.789-09",
    "seller_address": "Rua de Teste, 1",
}


def settings_data(**overrides):
    return {"whatsapp_number": "(24) 90000-0000", "notice": "", "seller_email": ""} | SELLER | overrides


@pytest.mark.parametrize("typed", ["(24) 90000-0000", "24900000000", "+55 24 90000-0000", "5524900000000"])
def test_the_whatsapp_number_accepts_the_way_people_write_it(admin_client, typed):
    admin_client.post(SETTINGS_URL, settings_data(whatsapp_number=typed))

    assert StoreSettings.load().whatsapp_number == "5524900000000"


@pytest.mark.parametrize("typed", ["", "90000-0000", "abc", "5500000000000"])
def test_a_wrong_whatsapp_number_is_refused(admin_client, typed):
    before = StoreSettings.load().whatsapp_number

    response = admin_client.post(SETTINGS_URL, settings_data(whatsapp_number=typed))

    assert response.status_code == 200
    assert StoreSettings.load().whatsapp_number == before


@pytest.mark.parametrize(
    ("typed", "saved"),
    [
        ("12345678909", "123.456.789-09"),
        ("12345678000195", "12.345.678/0001-95"),
        ("12abc34501de35", "12.ABC.345/01DE-35"),
    ],
)
def test_the_document_is_formatted(admin_client, typed, saved):
    admin_client.post(SETTINGS_URL, settings_data(seller_document=typed))

    assert StoreSettings.load().seller_document == saved


def test_a_document_of_the_wrong_length_is_refused(admin_client):
    response = admin_client.post(SETTINGS_URL, settings_data(seller_document="123"))

    assert "O CPF tem 11 números" in response.content.decode()


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"whatsapp_number": "5500000000000"}, "o número do WhatsApp"),
        ({"seller_name": ""}, "o nome do vendedor"),
        ({"seller_document": ""}, "o CPF ou CNPJ"),
        ({"seller_address": ""}, "o endereço de contato"),
    ],
)
def test_an_incomplete_shop_does_not_open(admin_client, overrides, message):
    open_store(**(SELLER | {"accepting_orders": False} | overrides))

    response = admin_client.post(OPENING_URL, {"open": "1"}, follow=True)

    assert not StoreSettings.load().accepting_orders
    assert f"preencha e salve antes: {message}." in response.content.decode()


def test_a_complete_shop_opens_and_closes(admin_client):
    open_store(**SELLER, accepting_orders=False)

    admin_client.post(OPENING_URL, {"open": "1"})
    assert StoreSettings.load().accepting_orders

    admin_client.post(OPENING_URL, {"open": "0"})
    assert not StoreSettings.load().accepting_orders


def test_an_open_shop_keeps_its_legal_data(admin_client):
    open_store(**SELLER)

    response = admin_client.post(SETTINGS_URL, settings_data(seller_address=""))

    store = StoreSettings.load()
    assert "A loja está aberta" in response.content.decode()
    assert store.seller_address == SELLER["seller_address"]
    assert store.accepting_orders


def test_meeting_points_are_created_edited_and_deleted(admin_client):
    admin_client.post(reverse("panel:point_create"), {"novo-name": "Praça Brasil", "novo-is_active": "on"})
    point = MeetingPoint.objects.get()
    prefix = f"lugar-{point.id}"

    admin_client.post(
        reverse("panel:point_edit", args=[point.id]),
        {f"{prefix}-name": "Praça Brasil", f"{prefix}-details": "Sábado de manhã"},
    )
    point.refresh_from_db()
    assert point.details == "Sábado de manhã"
    assert not point.is_active

    admin_client.post(reverse("panel:point_delete", args=[point.id]))
    assert not MeetingPoint.objects.exists()


def test_a_meeting_point_without_a_name_shows_the_error(admin_client):
    response = admin_client.post(reverse("panel:point_create"), {"novo-name": ""})

    assert response.status_code == 200
    assert response.context["new_point"].errors
    assert not MeetingPoint.objects.exists()


def test_a_meeting_point_used_by_an_order_is_kept(admin_client):
    point = MeetingPoint.objects.create(name="Praça Brasil")
    make_order(meeting_point=point)

    response = admin_client.post(reverse("panel:point_delete", args=[point.id]), follow=True)

    assert MeetingPoint.objects.exists()
    assert "já foi usado em pedidos" in response.content.decode()
