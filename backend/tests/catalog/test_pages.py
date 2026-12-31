import re

import pytest
from django.core.management import CommandError, call_command
from django.urls import reverse

from apps.catalog.models import Category, Colorway, Product, Variant
from apps.store.models import MeetingPoint
from tests.support.factories import make_product, make_variant, open_store

pytestmark = pytest.mark.django_db

HTMX = {"HX-Request": "true"}
QUERIES_PER_PAGE = 12


def listed_names(response):
    return [card.product.name for card in response.context["cards"]]


def test_home_shows_products_and_active_meeting_points(client):
    make_variant(product=make_product(name="Raia"))
    MeetingPoint.objects.create(name="Praça Brasil", details="Sábado de manhã")
    MeetingPoint.objects.create(name="Lugar antigo", is_active=False)

    page = client.get(reverse("catalog:home")).content.decode()

    assert "Raia" in page
    assert "Praça Brasil" in page
    assert "Lugar antigo" not in page


def test_home_works_with_an_empty_catalog(client):
    assert client.get(reverse("catalog:home")).status_code == 200


def test_home_and_list_do_not_run_a_query_per_product(client, django_assert_max_num_queries):
    for _ in range(12):
        product = make_product()
        make_variant(product=product)
        make_variant(product=product, size=Variant.Size.SMALL)

    for url in (reverse("catalog:home"), reverse("catalog:list")):
        with django_assert_max_num_queries(QUERIES_PER_PAGE):
            client.get(url)


def test_product_page_does_not_run_a_query_per_color(client, django_assert_max_num_queries):
    product = make_product()
    for _ in range(6):
        make_variant(product=product)

    with django_assert_max_num_queries(QUERIES_PER_PAGE):
        client.get(product.get_absolute_url())


def test_hidden_products_and_products_without_colors_stay_out_of_the_list(client):
    make_variant(product=make_product(name="Escondida", is_active=False))
    make_product(name="Sem cor")
    make_variant(product=make_product(name="Visível"))

    assert listed_names(client.get(reverse("catalog:list"))) == ["Visível"]


def test_sold_out_products_go_last_and_are_marked(client):
    make_variant(product=make_product(name="Acabou", is_featured=True), stock=0)
    make_variant(product=make_product(name="Tem"))

    response = client.get(reverse("catalog:list"))

    assert listed_names(response) == ["Tem", "Acabou"]
    assert [card.is_sold_out for card in response.context["cards"]] == [False, True]
    assert "Esgotada" in response.content.decode()


def test_list_filters_by_category_and_size_together(client):
    kids = Category.objects.create(name="Infantis", slug="infantis")
    make_variant(product=make_product(name="Criança", category=kids), size=Variant.Size.KIDS)
    make_variant(product=make_product(name="Criança grande", category=kids), size=Variant.Size.SMALL)
    make_variant(product=make_product(name="Adulto"), size=Variant.Size.SMALL)

    response = client.get(reverse("catalog:list"), {"categoria": "infantis", "tamanho": "34-38"})

    assert listed_names(response) == ["Criança grande"]


def test_size_filter_ignores_sizes_without_stock(client):
    make_variant(size=Variant.Size.SMALL, stock=0)

    response = client.get(reverse("catalog:list"), {"tamanho": "34-38"})

    assert listed_names(response) == []
    assert "Nenhuma meia com esses filtros" in response.content.decode()


def test_card_shows_a_color_that_has_the_filtered_size(client):
    product = make_product()
    make_variant(product=product, name="Azul", size=Variant.Size.SMALL)
    make_variant(product=product, name="Verde", size=Variant.Size.LARGE)

    response = client.get(reverse("catalog:list"), {"tamanho": "44-48"})

    assert response.context["cards"][0].colorway.name == "Verde"


def test_unknown_filters_show_everything(client):
    make_variant(product=make_product(name="Raia"))

    response = client.get(reverse("catalog:list"), {"categoria": "nada", "tamanho": "99"})

    assert listed_names(response) == ["Raia"]


def test_filter_links_keep_the_other_filter(client):
    make_variant()

    page = client.get(reverse("catalog:list"), {"categoria": "esportivas"}).content.decode()

    assert "?categoria=esportivas&amp;tamanho=39-43" in page


def test_htmx_gets_only_the_results(client):
    make_variant()

    partial = client.get(reverse("catalog:list"), headers=HTMX)
    restored = client.get(reverse("catalog:list"), headers=HTMX | {"HX-History-Restore-Request": "true"})

    assert "<html" not in partial.content.decode()
    assert "<html" in restored.content.decode()
    assert "HX-Request" in partial["Vary"]


def test_product_page_opens_on_the_first_color_with_stock(client):
    product = make_product()
    make_variant(product=product, name="Azul", stock=0)
    make_variant(product=product, name="Verde", stock=2)

    assert client.get(product.get_absolute_url()).context["page"].colorway.name == "Verde"


def test_product_page_opens_the_color_in_the_address(client):
    product = make_product()
    make_variant(product=product, name="Azul")
    green = make_variant(product=product, name="Verde").colorway

    page = client.get(product.get_absolute_url(), {"cor": green.id}).context["page"]

    assert page.colorway == green


@pytest.mark.parametrize("color", ["", "abc", "-1", "²", "999999", "9" * 40])
def test_an_invalid_color_falls_back_to_the_first_one(client, color):
    variant = make_variant()

    response = client.get(variant.colorway.product.get_absolute_url(), {"cor": color})

    assert response.context["page"].colorway == variant.colorway


def test_changing_the_color_keeps_the_chosen_size_and_quantity(client):
    product = make_product()
    blue = make_variant(product=product, size=Variant.Size.MEDIUM)
    make_variant(product=product, size=Variant.Size.SMALL, name="Verde")
    green = Colorway.objects.get(name="Verde")
    green_medium = Variant.objects.create(colorway=green, size=Variant.Size.MEDIUM, stock=4)

    query = {"cor": green.id, "variant": blue.id, "quantity": 3}
    context = client.get(product.get_absolute_url(), query, headers=HTMX).context

    assert [size.variant for size in context["page"].sizes if size.is_selected] == [green_medium]
    assert context["chosen_quantity"] == 3


def test_a_sold_out_size_cannot_be_chosen(client):
    product = make_product()
    sold_out = make_variant(product=product, stock=0)
    Variant.objects.create(colorway=sold_out.colorway, size=Variant.Size.SMALL, stock=5)

    page = client.get(product.get_absolute_url()).content.decode()

    assert re.search(rf'value="{sold_out.id}" required disabled', page)


@pytest.mark.parametrize(("stock", "warns"), [(0, False), (1, True), (3, True), (4, False)])
def test_last_pairs_is_shown_only_when_it_is_true(client, stock, warns):
    variant = make_variant(stock=stock)

    page = client.get(variant.colorway.product.get_absolute_url()).content.decode()

    assert ("Últimos pares" in page) is warns


def test_a_sold_out_product_has_no_buy_button(client):
    variant = make_variant(stock=0)

    page = client.get(variant.colorway.product.get_absolute_url()).content.decode()

    assert "Esta meia esgotou" in page
    assert "Colocar no carrinho" not in page


def test_large_ids_are_not_written_with_a_thousand_separator(client):
    product = make_product()
    colorway = Colorway.objects.create(
        id=1234567,
        product=product,
        name="Azul",
        base_color="#1F3FD6",
        accent_color="#FFC83D",
    )
    Variant.objects.create(id=7654321, colorway=colorway, size=Variant.Size.MEDIUM, stock=5)

    page = client.get(product.get_absolute_url()).content.decode()
    home = client.get(reverse("catalog:home")).content.decode()

    assert 'value="7654321"' in page
    assert "?cor=1234567" in home
    assert "cor=1.234" not in page + home


@pytest.mark.parametrize("overrides", [{"is_active": False}, {}])
def test_products_that_are_not_for_sale_answer_404(client, overrides):
    product = make_product(**overrides)

    response = client.get(product.get_absolute_url())

    assert response.status_code == 404
    assert "Esta página não existe" in response.content.decode()


def test_the_page_says_when_the_products_are_examples(client):
    closed = client.get(reverse("catalog:home")).content.decode()
    open_store(notice="Hoje na praça até as 18h")
    opened = client.get(reverse("catalog:home")).content.decode()

    assert "Loja em montagem" in closed
    assert "Loja em montagem" not in opened
    assert "Hoje na praça até as 18h" in opened


def test_seller_data_appears_only_when_filled(client):
    open_store()
    assert "<address>" not in client.get(reverse("catalog:home")).content.decode()

    open_store(seller_name="João da Meia")
    assert "João da Meia" in client.get(reverse("catalog:home")).content.decode()


def test_pages_have_nothing_the_security_policy_blocks(client):
    product = make_product()
    make_variant(product=product, pattern=Colorway.Pattern.ARGYLE)

    for url in (reverse("catalog:home"), reverse("catalog:list"), product.get_absolute_url()):
        page = client.get(url).content.decode()

        assert not re.search(r"<style|\sstyle=|\son[a-z]+=|<script(?![^>]*\ssrc=)", page)


def test_seed_demo_can_run_twice():
    call_command("seed_demo")
    call_command("seed_demo")

    assert Product.objects.count() == 8
    assert Category.objects.count() == 3
    assert Variant.objects.filter(stock=0).exists()
    assert not Product.objects.exclude(composition="").exists()


def test_seed_demo_refuses_an_open_store():
    open_store()

    with pytest.raises(CommandError):
        call_command("seed_demo")

    assert not Product.objects.exists()

    call_command("seed_demo", force=True)
    assert Product.objects.exists()
