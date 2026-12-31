import pytest
from django.template.loader import render_to_string
from django.urls import reverse

from apps.catalog.models import Colorway, Variant
from apps.catalog.templatetags.tones import tone
from tests.support.factories import make_product, make_variant

pytestmark = pytest.mark.django_db


def draw(**overrides):
    values = {"id": 1234, "base_color": "#112233", "accent_color": "#445566"} | overrides
    return render_to_string("catalog/_sock.html", {"colorway": Colorway(**values)})


@pytest.mark.parametrize("height", Colorway.Height.values)
@pytest.mark.parametrize("pattern", ["stripes", "blocks", "argyle", "dots"])
def test_every_height_and_pattern_has_its_own_layers(height, pattern):
    drawing = draw(height=height, pattern=pattern)

    assert f"knit/small/{height}/shade" in drawing
    assert f"knit/small/{height}/{pattern}" in drawing
    assert "#445566" in drawing


def test_a_plain_sock_uses_only_its_main_color():
    drawing = draw(pattern="plain")

    assert "#112233" in drawing
    assert "#445566" not in drawing


def test_an_unknown_height_or_pattern_falls_back_to_a_plain_mid_sock():
    drawing = draw(height="../evil", pattern="../evil")

    assert "knit/small/mid/shade" in drawing
    assert "evil" not in drawing


def test_tones_repeat_and_accept_a_missing_id():
    assert [tone(number) for number in (None, 1, 2, 3, 4)] == ["tom-0", "tom-1", "tom-2", "tom-3", "tom-0"]


def test_home_offers_only_sizes_in_stock(client):
    product = make_product()
    make_variant(product=product, size=Variant.Size.SMALL, stock=3)
    make_variant(product=product, size=Variant.Size.LARGE, stock=0)

    sizes = client.get(reverse("catalog:home")).context["sizes"]

    assert [size.key for size in sizes] == ["34-38"]


def test_home_without_products_still_explains_how_to_buy(client):
    page = client.get(reverse("catalog:home")).content.decode()

    assert "Do site até a sua mão" in page
    assert "Exemplo de conversa" not in page
