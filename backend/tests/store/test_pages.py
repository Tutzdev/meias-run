from datetime import timedelta
from unittest.mock import patch
from xml.etree import ElementTree

import pytest
from django.db import OperationalError
from django.urls import reverse

from apps.store.legal import describe_duration
from apps.store.models import MeetingPoint
from tests.support.factories import make_product, open_store

pytestmark = pytest.mark.django_db

SITEMAP_LOC = "{http://www.sitemaps.org/schemas/sitemap/0.9}loc"


def page_text(client, name):
    response = client.get(reverse(name))

    assert response.status_code == 200
    return response.content.decode()


@pytest.mark.parametrize(
    ("duration", "expected"),
    [
        (timedelta(minutes=30), "30 minutos"),
        (timedelta(hours=1), "1 hora"),
        (timedelta(hours=48), "48 horas"),
        (timedelta(minutes=61), "1 hora e 1 minuto"),
        (timedelta(minutes=150), "2 horas e 30 minutos"),
    ],
)
def test_duration_is_described_in_plain_portuguese(duration, expected):
    assert describe_duration(duration) == expected


def test_terms_show_the_hold_times_from_the_settings(client, settings):
    settings.ORDER_ONLINE_HOLD = timedelta(minutes=45)
    settings.ORDER_ARRANGED_HOLD = timedelta(hours=36)

    text = page_text(client, "store:terms")

    assert "por 45 minutos, se você escolheu pagar no site" in text
    assert "por 36 horas, se você escolheu combinar" in text


def test_terms_state_hand_delivery_only_and_consumer_deadlines(client):
    text = page_text(client, "store:terms")

    assert "Não há envio por Correios, transportadora, motoboy ou qualquer tipo de frete." in text
    assert "Você tem 7 dias" in text
    assert "Você tem 90 dias" in text
    assert "30 de dezembro de 2026" in text


def test_terms_do_not_invent_seller_details(client):
    text = page_text(client, "store:terms")

    assert "aparecem aqui antes de a loja abrir" in text


def test_terms_identify_the_seller_when_details_are_filled(client):
    open_store(
        seller_name="Vendedor Teste",
        seller_document="000.000.000-00",
        seller_address="Rua Teste, 1",
        seller_email="contato@example.com",
    )

    text = page_text(client, "store:terms")

    assert "Vendedor Teste" in text
    assert "000.000.000-00" in text
    assert "Rua Teste, 1" in text
    assert "contato@example.com" in text
    assert "aparecem aqui antes" not in text


@pytest.mark.parametrize(
    ("document", "label"),
    [("000.000.000-00", "CPF"), ("00.000.000/0000-00", "CNPJ")],
)
def test_the_seller_document_is_named_by_its_kind(document, label):
    assert open_store(seller_document=document).document_label == label


def test_terms_say_there_is_no_physical_shop(client):
    open_store(seller_name="Vendedor Teste", seller_document="000.000.000-00", seller_address="Rua Teste")

    assert "não há loja física" in page_text(client, "store:terms")


@pytest.mark.parametrize("name", ["store:terms", "store:privacy"])
def test_every_topic_link_points_to_a_section(client, name):
    text = page_text(client, name)
    index = text.split('class="legal-indice"')[1].split("</nav>")[0]
    anchors = [part.split('"')[0] for part in index.split('href="#')[1:]]

    assert anchors
    assert all(f'<section id="{anchor}">' in text for anchor in anchors)


def test_privacy_offers_a_contact_link_to_the_store_whatsapp(client):
    open_store(whatsapp_number="5524900000000")

    assert "https://wa.me/5524900000000" in page_text(client, "store:privacy")


def test_how_it_works_lists_only_active_meeting_points(client):
    MeetingPoint.objects.create(name="Praça ativa", details="Sábado de manhã")
    MeetingPoint.objects.create(name="Praça escondida", is_active=False)

    text = page_text(client, "store:how_it_works")

    assert "Praça ativa" in text
    assert "Sábado de manhã" in text
    assert "Praça escondida" not in text


def test_how_it_works_mentions_mercado_pago_only_when_enabled(client, settings):
    assert "Mercado Pago" not in page_text(client, "store:how_it_works")

    settings.MERCADOPAGO_ENABLED = True
    settings.MERCADOPAGO_ACCESS_TOKEN = "token"

    assert "Mercado Pago" in page_text(client, "store:how_it_works")


def test_robots_blocks_everything_while_the_store_is_closed(client):
    assert page_text(client, "store:robots").split() == ["User-agent:", "*", "Disallow:", "/"]


def test_robots_blocks_only_private_paths_when_the_store_is_open(client, settings):
    settings.SITE_URL = "https://loja.example"
    open_store()

    lines = page_text(client, "store:robots").splitlines()

    assert [line for line in lines if line.startswith("Disallow")] == [
        "Disallow: /painel/",
        "Disallow: /carrinho/",
        "Disallow: /pedido/",
        "Disallow: /pagamento/",
    ]
    assert "Sitemap: https://loja.example/sitemap.xml" in lines


def test_sitemap_lists_public_pages_and_active_products(client, settings):
    settings.SITE_URL = "https://loja.example"
    make_product(slug="meia-visivel")
    make_product(slug="meia-escondida", is_active=False)

    response = client.get(reverse("store:sitemap"))
    locations = [node.text for node in ElementTree.fromstring(response.content).iter(SITEMAP_LOC)]

    assert response["Content-Type"] == "application/xml"
    assert locations == [
        "https://loja.example/",
        "https://loja.example/meias/",
        "https://loja.example/como-funciona/",
        "https://loja.example/meias/meia-visivel/",
    ]


def test_health_answers_ok_when_the_database_responds(client):
    response = client.get(reverse("store:health"))

    assert response.status_code == 200
    assert response.content == b"ok"


def test_health_answers_503_without_details_when_the_database_fails(client):
    with patch("apps.store.views.connection.cursor", side_effect=OperationalError("password leaked")):
        response = client.get(reverse("store:health"))

    assert response.status_code == 503
    assert response.content == b"unavailable"


@pytest.mark.parametrize("name", ["how_it_works", "terms", "privacy", "robots", "sitemap", "health"])
def test_pages_are_read_only(client, name):
    assert client.post(reverse(f"store:{name}")).status_code == 405
