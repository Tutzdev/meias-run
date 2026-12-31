from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from django.db import transaction
from django.db.models import QuerySet
from django.utils.text import slugify

from apps.catalog.models import Category, Colorway, Product, Variant
from apps.orders.models import Order
from apps.panel.services.photos import delete_after_commit
from apps.panel.services.stock import StockEdit, StockSurprise, apply_edits

SLUG_BASE_LENGTH = 60
SLUG_FALLBACK = "meia"


class HeldByOpenOrders(Exception):
    def __init__(self, codes: Sequence[str]) -> None:
        super().__init__(", ".join(codes))
        self.codes = codes


@dataclass(frozen=True)
class SizeStock:
    size: str
    shown: int | None
    wanted: int | None


@dataclass(frozen=True)
class ColorwayDraft:
    colorway: Colorway
    sizes: tuple[SizeStock, ...]
    changed: bool
    removed: bool


@transaction.atomic
def save_product(product: Product, new_category: str, drafts: Sequence[ColorwayDraft]) -> list[StockSurprise]:
    previous_category = Category.objects.filter(products=product.pk).first() if product.pk else None
    _lock_variants(product)

    if new_category:
        product.category = _category_named(new_category)

    if not product.slug:
        product.slug = _free_slug(Product.objects.all(), product.name)

    product.save()
    _drop_if_empty(previous_category)

    for draft in drafts:
        if draft.removed:
            _remove_colorway(draft.colorway)

    surprises = []
    for draft in drafts:
        if not draft.removed:
            surprises += _save_colorway(product, draft)

    return surprises


@transaction.atomic
def delete_product(product: Product) -> None:
    _lock_variants(product)

    for colorway in product.colorways.all():
        _remove_colorway(colorway)

    category = product.category
    product.delete()
    _drop_if_empty(category)


def _lock_variants(product: Product) -> None:
    if product.pk:
        list(Variant.objects.select_for_update(of=("self",)).filter(colorway__product=product).order_by("id"))


def _category_named(name: str) -> Category:
    existing = Category.objects.filter(name__iexact=name).first()
    return existing or Category.objects.create(name=name, slug=_free_slug(Category.objects.all(), name))


def _drop_if_empty(category: Category | None) -> None:
    if category and not category.products.exists():
        category.delete()


def _free_slug(queryset: QuerySet, name: str) -> str:
    base = slugify(name)[:SLUG_BASE_LENGTH].strip("-") or SLUG_FALLBACK
    taken = set(queryset.filter(slug__startswith=base).values_list("slug", flat=True))
    slug = base
    suffix = 2

    while slug in taken:
        slug = f"{base}-{suffix}"
        suffix += 1

    return slug


def _save_colorway(product: Product, draft: ColorwayDraft) -> list[StockSurprise]:
    colorway = draft.colorway

    if draft.changed:
        previous_photo = _stored_photo(colorway)
        colorway.product = product
        colorway.save()

        if previous_photo != colorway.photo.name:
            delete_after_commit(previous_photo)

    return _save_sizes(colorway, draft.sizes)


def _save_sizes(colorway: Colorway, sizes: Iterable[SizeStock]) -> list[StockSurprise]:
    existing = {variant.size: variant for variant in colorway.variants.all()}
    edits = []

    for stock in sizes:
        variant = existing.get(stock.size)

        if stock.wanted is None:
            if variant and stock.shown is not None:
                _remove_variant(variant)
        elif variant is None:
            Variant.objects.create(colorway=colorway, size=stock.size, stock=stock.wanted)
        else:
            edits.append(StockEdit(variant.id, stock.shown or 0, stock.wanted))

    return apply_edits(edits)


def _remove_colorway(colorway: Colorway) -> None:
    _ensure_free(colorway.variants.all())
    delete_after_commit(_stored_photo(colorway))
    colorway.delete()


def _remove_variant(variant: Variant) -> None:
    _ensure_free([variant])
    variant.delete()


def _ensure_free(variants: Iterable[Variant]) -> None:
    codes = (
        Order.objects.filter(status__in=Order.OPEN_STATUSES, items__variant__in=variants)
        .values_list("code", flat=True)
        .distinct()
    )
    if codes:
        raise HeldByOpenOrders(list(codes))


def _stored_photo(colorway: Colorway) -> str:
    return Colorway.objects.filter(pk=colorway.pk).values_list("photo", flat=True).first() or ""
