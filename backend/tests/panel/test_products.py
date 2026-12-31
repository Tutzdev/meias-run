from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import F
from django.urls import reverse
from PIL import Image

from apps.catalog.models import Category, Colorway, Product, Variant
from apps.orders.models import Order, OrderItem
from tests.support.factories import make_order, make_product, make_variant, open_store

pytestmark = pytest.mark.django_db

LIST_URL = reverse("panel:products")
CREATE_URL = reverse("panel:product_create")


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


def edit_url(product):
    return reverse("panel:product_edit", args=[product.id])


def photo_file():
    buffer = BytesIO()
    Image.new("RGB", (40, 50), "navy").save(buffer, "JPEG")
    return SimpleUploadedFile("foto.jpg", buffer.getvalue(), content_type="image/jpeg")


def new_color(name="Azul", **overrides):
    return {
        "name": name,
        "base_color": "#1f3fd6",
        "accent_color": "#ffc83d",
        "pattern": "stripes",
        "height": "mid",
        "stock_medium": "5",
    } | overrides


def saved_color(colorway, **overrides):
    values = new_color(colorway.name, id=colorway.id, stock_medium="")

    for variant in colorway.variants.all():
        size = Variant.Size(variant.size).name.lower()
        values |= {f"stock_{size}": variant.stock, f"shown_{size}": variant.stock}

    return values | overrides


def product_data(*colors, **overrides):
    data = {
        "name": "Meia de corrida",
        "price": "19,90",
        "category": "",
        "new_category": "Esportivas",
        "is_active": "on",
        "cores-TOTAL_FORMS": len(colors),
        "cores-INITIAL_FORMS": sum("id" in color for color in colors),
    }

    for index, color in enumerate(colors):
        data |= {f"cores-{index}-{field}": value for field, value in color.items()}

    return data | overrides


def test_creating_a_product_with_two_colors_and_a_new_category(admin_client):
    data = product_data(new_color(), new_color("Preta", stock_medium="", stock_small="0", stock_large="3"))

    response = admin_client.post(CREATE_URL, data)

    product = Product.objects.get()
    assert response.url == LIST_URL
    assert product.price == Decimal("19.90")
    assert product.slug == "meia-de-corrida"
    assert product.category.name == "Esportivas"
    assert list(product.colorways.values_list("name", "position")) == [("Azul", 0), ("Preta", 1)]
    assert list(Variant.objects.filter(colorway__name="Preta").values_list("size", "stock")) == [
        ("34-38", 0),
        ("44-48", 3),
    ]


@pytest.mark.parametrize(
    ("typed", "price"),
    [("19,90", "19.90"), ("19.90", "19.90"), ("R$ 25", "25.00"), ("1.234,50", "1234.50")],
)
def test_the_price_accepts_the_way_people_write_it(admin_client, typed, price):
    admin_client.post(CREATE_URL, product_data(new_color(), price=typed))

    assert Product.objects.get().price == Decimal(price)


@pytest.mark.parametrize(
    "overrides",
    [{"price": "0"}, {"price": "-5"}, {"price": "dez"}, {"name": ""}, {"new_category": ""}, {"cores-0-name": ""}],
)
def test_an_incomplete_product_is_not_saved(admin_client, overrides):
    response = admin_client.post(CREATE_URL, product_data(new_color(), **overrides))

    assert response.status_code == 200
    assert "Ainda não foi salva" in response.content.decode()
    assert not Product.objects.exists()


@pytest.mark.parametrize(
    "color",
    [
        new_color(base_color="red"),
        new_color(base_color='"/><script>alert(1)</script>'),
        new_color(pattern="zebra"),
        new_color(stock_medium="-1"),
        new_color(stock_medium=""),
    ],
)
def test_an_invalid_color_is_refused(admin_client, color):
    response = admin_client.post(CREATE_URL, product_data(color))

    assert response.status_code == 200
    assert "<script>alert" not in response.content.decode()
    assert not Product.objects.exists()


def test_two_colors_cannot_have_the_same_name(admin_client):
    admin_client.post(CREATE_URL, product_data(new_color(), new_color()))

    assert not Product.objects.exists()


def test_an_existing_category_is_reused_whatever_the_case(admin_client):
    category = Category.objects.create(name="Esportivas", slug="esportivas")

    admin_client.post(CREATE_URL, product_data(new_color(), new_category="ESPORTIVAS"))

    assert Product.objects.get().category == category


def test_slugs_are_unique_and_stay_the_same_on_edit(admin_client):
    admin_client.post(CREATE_URL, product_data(new_color()))
    admin_client.post(CREATE_URL, product_data(new_color()))
    product = Product.objects.get(slug="meia-de-corrida-2")

    admin_client.post(edit_url(product), product_data(saved_color(product.colorways.get()), name="Outro nome"))

    product.refresh_from_db()
    assert product.name == "Outro nome"
    assert product.slug == "meia-de-corrida-2"


def test_a_category_left_empty_by_an_edit_goes_away(admin_client):
    admin_client.post(CREATE_URL, product_data(new_color(), new_category="Esportvas"))
    product = Product.objects.get()

    admin_client.post(edit_url(product), product_data(saved_color(product.colorways.get()), new_category="Esportivas"))

    assert list(Category.objects.values_list("name", flat=True)) == ["Esportivas"]


def test_editing_keeps_a_sale_made_in_the_meantime(admin_client):
    variant = make_variant(stock=5)
    data = product_data(saved_color(variant.colorway, stock_medium="8"))
    Variant.objects.filter(id=variant.id).update(stock=F("stock") - 2)

    response = admin_client.post(edit_url(variant.colorway.product), data, follow=True)

    variant.refresh_from_db()
    assert variant.stock == 6
    assert "mudou de 5 para 3" in response.content.decode()


def test_an_empty_size_is_no_longer_sold(admin_client):
    variant = make_variant()
    data = product_data(saved_color(variant.colorway, stock_medium="", stock_small="2"))

    admin_client.post(edit_url(variant.colorway.product), data)

    assert list(variant.colorway.variants.values_list("size", "stock")) == [("34-38", 2)]


def test_colors_are_added_and_removed_in_one_save(admin_client):
    variant = make_variant(name="Velha")
    data = product_data(saved_color(variant.colorway, DELETE="on"), new_color("Nova"))

    admin_client.post(edit_url(variant.colorway.product), data)

    assert list(Colorway.objects.values_list("name", flat=True)) == ["Nova"]


def test_a_product_always_keeps_one_color(admin_client):
    variant = make_variant()

    response = admin_client.post(
        edit_url(variant.colorway.product),
        product_data(saved_color(variant.colorway, DELETE="on")),
    )

    assert "pelo menos uma cor" in response.content.decode()
    assert Colorway.objects.exists()


def test_a_color_held_by_an_open_order_stays(admin_client):
    variant = make_variant(name="Velha")
    order = make_order(variant)
    data = product_data(saved_color(variant.colorway, DELETE="on"), new_color("Nova"))

    response = admin_client.post(edit_url(variant.colorway.product), data)

    assert order.code in response.content.decode()
    assert list(Colorway.objects.values_list("name", flat=True)) == ["Velha"]


def test_deleting_a_product_keeps_the_order_history(admin_client):
    variant = make_variant()
    order = make_order(variant, status=Order.Status.DELIVERED)

    admin_client.post(reverse("panel:product_delete", args=[variant.colorway.product_id]))

    item = OrderItem.objects.get(order=order)
    assert not Product.objects.exists()
    assert item.variant is None
    assert item.product_name == variant.colorway.product.name


def test_a_product_held_by_an_open_order_is_not_deleted(admin_client):
    variant = make_variant()
    order = make_order(variant)

    response = admin_client.post(reverse("panel:product_delete", args=[variant.colorway.product_id]), follow=True)

    assert Product.objects.exists()
    assert order.code in response.content.decode()


def test_replacing_and_removing_photos_cleans_the_disk(admin_client, media, django_capture_on_commit_callbacks):
    admin_client.post(CREATE_URL, product_data(new_color(photo=photo_file())))
    colorway = Colorway.objects.get()
    first = Path(colorway.photo.path)
    assert first.suffix == ".webp" and first.exists()

    with django_capture_on_commit_callbacks(execute=True):
        admin_client.post(edit_url(colorway.product), product_data(saved_color(colorway, photo=photo_file())))

    colorway.refresh_from_db()
    second = Path(colorway.photo.path)
    assert second.exists() and not first.exists()

    with django_capture_on_commit_callbacks(execute=True):
        admin_client.post(edit_url(colorway.product), product_data(saved_color(colorway, **{"photo-clear": "on"})))

    colorway.refresh_from_db()
    assert not colorway.photo
    assert not second.exists()


def test_a_fake_photo_is_refused_with_a_clear_message(admin_client):
    fake = SimpleUploadedFile("foto.jpg", b"<script>alert(1)</script>", content_type="image/jpeg")

    response = admin_client.post(CREATE_URL, product_data(new_color(photo=fake)))

    assert "Não consegui abrir este arquivo" in response.content.decode()
    assert not Product.objects.exists()


def test_the_visibility_switch_hides_and_shows(admin_client):
    product = make_variant().colorway.product
    url = reverse("panel:product_visibility", args=[product.id])

    admin_client.post(url, {"visible": "0"})
    product.refresh_from_db()
    assert not product.is_active

    response = admin_client.post(url, {"visible": "1"}, headers={"HX-Request": "true"})
    product.refresh_from_db()
    assert product.is_active
    assert 'aria-checked="true"' in response.content.decode()


def test_the_list_does_not_query_per_product(admin_client, django_assert_max_num_queries):
    open_store()

    for _ in range(12):
        make_variant(product=make_product())

    with django_assert_max_num_queries(7):
        response = admin_client.get(LIST_URL)

    assert response.content.decode().count("5 pares") == 12


def test_a_new_color_arrives_with_the_next_number(admin_client):
    page = admin_client.get(reverse("panel:colorway_row"), {"cores-TOTAL_FORMS": "2"}).content.decode()

    assert 'name="cores-2-name"' in page
    assert 'value="3"' in page


@pytest.mark.parametrize("total", ["", "-1", "abc", "12", "99999999"])
def test_the_new_color_number_is_checked(admin_client, total):
    assert admin_client.get(reverse("panel:colorway_row"), {"cores-TOTAL_FORMS": total}).status_code == 400


def test_the_preview_draws_the_chosen_colors(admin_client):
    query = {
        "prefix": "cores-0",
        "cores-0-base_color": "#112233",
        "cores-0-accent_color": "#445566",
        "cores-0-pattern": "stripes",
        "cores-0-height": "high",
    }

    page = admin_client.get(reverse("panel:sock_preview"), query).content.decode()

    assert "#112233" in page and "#445566" in page
    assert admin_client.get(reverse("panel:sock_preview"), query | {"cores-0-base_color": "x"}).status_code == 400


def test_copying_a_product_brings_everything_but_name_colors_and_stock(admin_client):
    source = make_product(name="Raia", price=Decimal("24.90"), description="Cano longo.")
    make_variant(product=source, stock=7, height="high", pattern="stripes")

    context = admin_client.get(CREATE_URL, {"copiar": source.id}).context
    colorway = context["colorways"].forms[0]

    assert context["form"]["price"].value() == Decimal("24.90")
    assert context["form"]["description"].value() == "Cano longo."
    assert context["form"]["category"].value() == source.category_id
    assert context["form"]["name"].value() in (None, "")
    assert (colorway["pattern"].value(), colorway["height"].value()) == ("stripes", "high")
    assert colorway["stock_medium"].value() is None


def test_a_copy_is_saved_as_a_new_product(admin_client):
    source = make_product(name="Raia")
    make_variant(product=source)

    admin_client.post(f"{CREATE_URL}?copiar={source.id}", product_data(new_color(), name="Raia curta"))

    assert set(Product.objects.values_list("name", flat=True)) == {"Raia", "Raia curta"}


@pytest.mark.parametrize("unknown", ["999999", "abc", "", "-1"])
def test_copying_an_unknown_product_opens_an_empty_form(admin_client, unknown):
    response = admin_client.get(CREATE_URL, {"copiar": unknown})

    assert response.status_code == 200
    assert "copied_from" not in response.context


def test_a_new_product_starts_in_the_first_category(admin_client):
    category = make_product().category

    form = admin_client.get(CREATE_URL).context["form"]

    assert form["category"].value() == category.id
