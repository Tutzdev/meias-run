from argparse import ArgumentParser
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.catalog.models import Category, Colorway, Product, Variant
from apps.store.models import StoreSettings

Pattern = Colorway.Pattern
Height = Colorway.Height
Size = Variant.Size


@dataclass(frozen=True)
class DemoColor:
    name: str
    base: str
    accent: str
    pattern: str
    stock: Mapping[str, int]


@dataclass(frozen=True)
class DemoProduct:
    category: str
    name: str
    slug: str
    price: str
    height: str
    description: str
    colors: tuple[DemoColor, ...]
    is_featured: bool = False


CATEGORIES = {
    "esportivas": "Esportivas",
    "casuais": "Casuais",
    "infantis": "Infantis",
}

PRODUCTS = (
    DemoProduct(
        category="esportivas",
        name="Raia",
        slug="raia",
        price="24.90",
        height=Height.HIGH,
        description="Cano longo com listras no alto, como as linhas de uma pista.",
        is_featured=True,
        colors=(
            DemoColor("Branca com azul", "#FFFFFF", "#1F3FD6", Pattern.STRIPES, {Size.SMALL: 8, Size.MEDIUM: 12}),
            DemoColor("Azul com amarelo", "#1F3FD6", "#FFC83D", Pattern.STRIPES, {Size.SMALL: 2, Size.MEDIUM: 6}),
            DemoColor("Preta com vermelho", "#1C1D22", "#E23B3B", Pattern.STRIPES, {Size.SMALL: 0, Size.MEDIUM: 5}),
        ),
    ),
    DemoProduct(
        category="esportivas",
        name="Largada",
        slug="largada",
        price="19.90",
        height=Height.LOW,
        description="Cano curto, para usar com tênis baixo.",
        is_featured=True,
        colors=(
            DemoColor("Amarela com azul", "#FFC83D", "#1F3FD6", Pattern.BLOCKS, {Size.MEDIUM: 9, Size.LARGE: 4}),
            DemoColor("Branca com laranja", "#FFFFFF", "#FF6B2C", Pattern.BLOCKS, {Size.MEDIUM: 7, Size.LARGE: 0}),
        ),
    ),
    DemoProduct(
        category="casuais",
        name="Losango",
        slug="losango",
        price="22.90",
        height=Height.MID,
        description="Cano médio com losangos em duas cores.",
        is_featured=True,
        colors=(
            DemoColor("Verde com creme", "#1F6B52", "#F3E3B8", Pattern.ARGYLE, {Size.SMALL: 5, Size.MEDIUM: 8}),
            DemoColor("Vinho com rosa", "#7A1F3D", "#F5A3B7", Pattern.ARGYLE, {Size.SMALL: 3, Size.MEDIUM: 1}),
        ),
    ),
    DemoProduct(
        category="infantis",
        name="Bolinha",
        slug="bolinha",
        price="14.90",
        height=Height.MID,
        description="Cano médio com bolinhas, em tamanho infantil.",
        is_featured=True,
        colors=(
            DemoColor("Rosa com branco", "#F26B9A", "#FFFFFF", Pattern.DOTS, {Size.KIDS: 10}),
            DemoColor("Azul-claro com amarelo", "#6EC1F2", "#FFE27A", Pattern.DOTS, {Size.KIDS: 6}),
        ),
    ),
    DemoProduct(
        category="casuais",
        name="Lisa",
        slug="lisa",
        price="16.90",
        height=Height.MID,
        description="Uma cor só, cano médio.",
        colors=(
            DemoColor("Preta", "#1C1D22", "#1C1D22", Pattern.PLAIN, {Size.SMALL: 9, Size.MEDIUM: 15, Size.LARGE: 6}),
            DemoColor("Branca", "#FFFFFF", "#FFFFFF", Pattern.PLAIN, {Size.SMALL: 7, Size.MEDIUM: 11, Size.LARGE: 3}),
            DemoColor("Cinza", "#9AA2B8", "#9AA2B8", Pattern.PLAIN, {Size.SMALL: 0, Size.MEDIUM: 4, Size.LARGE: 0}),
        ),
    ),
    DemoProduct(
        category="esportivas",
        name="Volta",
        slug="volta",
        price="21.90",
        height=Height.MID,
        description="Cano médio com calcanhar e ponta em outra cor.",
        colors=(
            DemoColor("Laranja com azul", "#FF6B2C", "#121C4A", Pattern.BLOCKS, {Size.SMALL: 4, Size.MEDIUM: 6}),
            DemoColor("Cinza com verde", "#C9CEDB", "#0B7A4B", Pattern.BLOCKS, {Size.SMALL: 6, Size.MEDIUM: 2}),
        ),
    ),
    DemoProduct(
        category="infantis",
        name="Recreio",
        slug="recreio",
        price="14.90",
        height=Height.HIGH,
        description="Cano longo listrado, em tamanho infantil.",
        colors=(
            DemoColor("Vermelha com branco", "#E23B3B", "#FFFFFF", Pattern.STRIPES, {Size.KIDS: 8}),
            DemoColor("Verde com amarelo", "#2F9E5B", "#FFC83D", Pattern.STRIPES, {Size.KIDS: 5}),
        ),
    ),
    DemoProduct(
        category="casuais",
        name="Domingo",
        slug="domingo",
        price="18.90",
        height=Height.LOW,
        description="Cano curto com bolinhas pequenas.",
        colors=(DemoColor("Lilás com branco", "#A58BE0", "#FFFFFF", Pattern.DOTS, {Size.SMALL: 0, Size.MEDIUM: 0}),),
    ),
)


class Command(BaseCommand):
    help = "Cria produtos de exemplo enquanto a loja ainda não aceita pedidos."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--force", action="store_true", help="Cria mesmo com a loja aberta para pedidos.")

    def handle(self, *args: Any, **options: Any) -> None:
        if StoreSettings.load().accepting_orders and not options["force"]:
            raise CommandError("A loja está aberta para pedidos. Use --force para criar os exemplos mesmo assim.")

        created = seed_products()
        self.stdout.write(self.style.SUCCESS(f"Produtos de exemplo criados: {created}."))


@transaction.atomic
def seed_products() -> int:
    categories = {
        slug: Category.objects.get_or_create(slug=slug, defaults={"name": name, "position": position})[0]
        for position, (slug, name) in enumerate(CATEGORIES.items())
    }
    return sum(_create_product(demo, categories[demo.category]) for demo in reversed(PRODUCTS))


def _create_product(demo: DemoProduct, category: Category) -> bool:
    product, created = Product.objects.get_or_create(
        slug=demo.slug,
        defaults={
            "category": category,
            "name": demo.name,
            "description": demo.description,
            "price": Decimal(demo.price),
            "is_featured": demo.is_featured,
        },
    )

    if created:
        _create_colorways(product, demo)

    return created


def _create_colorways(product: Product, demo: DemoProduct) -> None:
    for position, color in enumerate(demo.colors):
        colorway = Colorway.objects.create(
            product=product,
            name=color.name,
            base_color=color.base,
            accent_color=color.accent,
            pattern=color.pattern,
            height=demo.height,
            position=position,
        )
        Variant.objects.bulk_create(
            Variant(colorway=colorway, size=size, stock=stock) for size, stock in color.stock.items()
        )
