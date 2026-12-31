from dataclasses import dataclass

from apps.catalog.models import Colorway, Product, Variant

LAST_PAIRS_LIMIT = 3


@dataclass(frozen=True)
class SizeOption:
    variant: Variant
    is_selected: bool

    @property
    def is_available(self) -> bool:
        return self.variant.is_available

    @property
    def has_last_pairs(self) -> bool:
        return 0 < self.variant.stock <= LAST_PAIRS_LIMIT


@dataclass(frozen=True)
class ProductPage:
    product: Product
    colorway: Colorway
    colorways: tuple[Colorway, ...]
    sizes: tuple[SizeOption, ...]

    @property
    def is_available(self) -> bool:
        return any(size.is_available for size in self.sizes)

    @property
    def has_other_colors(self) -> bool:
        return any(
            variant.is_available
            for colorway in self.colorways
            if colorway != self.colorway
            for variant in colorway.variants.all()
        )


def build_product_page(
    product: Product,
    colorway_id: int | None = None,
    chosen_variant_id: int | None = None,
) -> ProductPage:
    colorways = tuple(product.colorways.all())
    colorway = _choose_colorway(colorways, colorway_id)

    return ProductPage(
        product=product,
        colorway=colorway,
        colorways=colorways,
        sizes=_size_options(colorway, _chosen_size(colorways, chosen_variant_id)),
    )


def _choose_colorway(colorways: tuple[Colorway, ...], colorway_id: int | None) -> Colorway:
    requested = next((colorway for colorway in colorways if colorway.id == colorway_id), None)

    if requested:
        return requested

    in_stock = (colorway for colorway in colorways if any(v.is_available for v in colorway.variants.all()))
    return next(in_stock, colorways[0])


def _chosen_size(colorways: tuple[Colorway, ...], variant_id: int | None) -> str | None:
    sizes = (variant.size for colorway in colorways for variant in colorway.variants.all() if variant.id == variant_id)
    return next(sizes, None)


def _size_options(colorway: Colorway, chosen_size: str | None) -> tuple[SizeOption, ...]:
    variants = tuple(colorway.variants.all())
    available = [variant for variant in variants if variant.is_available]
    only_size = available[0].size if len(available) == 1 else None

    return tuple(
        SizeOption(
            variant=variant,
            is_selected=variant.is_available and variant.size in (chosen_size, only_size),
        )
        for variant in variants
    )
