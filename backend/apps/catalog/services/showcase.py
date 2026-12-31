from collections.abc import Iterable
from dataclasses import dataclass

from django.db.models import Exists, OuterRef, QuerySet

from apps.catalog.models import Category, Colorway, Product, Variant

NULL_CHARACTER = "\x00"


@dataclass(frozen=True)
class Filters:
    category: Category | None = None
    size: str | None = None

    @property
    def is_empty(self) -> bool:
        return self.category is None and self.size is None


NO_FILTERS = Filters()


@dataclass(frozen=True)
class ProductCard:
    product: Product
    colorway: Colorway
    colorways: tuple[Colorway, ...]
    is_sold_out: bool


def parse_filters(category_slug: str, size: str) -> Filters:
    return Filters(
        category=_find_category(category_slug),
        size=size if size in Variant.Size.values else None,
    )


def product_cards(filters: Filters = NO_FILTERS, limit: int | None = None) -> list[ProductCard]:
    products = _visible_products(filters)[:limit]
    return [_build_card(product, filters.size) for product in products]


def _find_category(slug: str) -> Category | None:
    if not slug or NULL_CHARACTER in slug:
        return None

    return Category.objects.filter(slug=slug).first()


def filter_categories() -> QuerySet[Category]:
    active = Product.objects.filter(category=OuterRef("pk"), is_active=True, colorways__isnull=False)
    return Category.objects.filter(Exists(active))


def filter_sizes() -> list[Variant.Size]:
    offered = set(
        Variant.objects.filter(colorway__product__is_active=True, stock__gt=0)
        .order_by()
        .values_list("size", flat=True)
        .distinct()
    )
    return [size for size in Variant.Size if size.value in offered]


def _visible_products(filters: Filters) -> QuerySet[Product]:
    in_stock = Variant.objects.filter(colorway__product=OuterRef("pk"), stock__gt=0)
    products = Product.objects.filter(
        Exists(Colorway.objects.filter(product=OuterRef("pk"))),
        is_active=True,
    ).annotate(has_stock=Exists(in_stock))

    if filters.category:
        products = products.filter(category=filters.category)

    if filters.size:
        products = products.filter(Exists(in_stock.filter(size=filters.size)))

    return products.order_by("-has_stock", *Product._meta.ordering).prefetch_related("colorways__variants")


def _build_card(product: Product, size: str | None) -> ProductCard:
    colorways = tuple(product.colorways.all())
    available = [colorway for colorway in colorways if _has_stock(colorway.variants.all(), size)]

    return ProductCard(
        product=product,
        colorway=available[0] if available else colorways[0],
        colorways=colorways,
        is_sold_out=not available,
    )


def _has_stock(variants: Iterable[Variant], size: str | None) -> bool:
    return any(variant.is_available and size in (None, variant.size) for variant in variants)
