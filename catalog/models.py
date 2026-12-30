from decimal import Decimal

from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse

hex_color_validator = RegexValidator(regex=r"^#[0-9A-Fa-f]{6}$", message="Use uma cor no formato #1F3FD6.")


class Category(models.Model):
    name = models.CharField("Nome", max_length=60, unique=True)
    slug = models.SlugField(max_length=70, unique=True)
    position = models.PositiveSmallIntegerField("Ordem", default=0)

    class Meta:
        ordering = ["position", "name"]

    def __str__(self) -> str:
        return self.name


class Product(models.Model):
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
        verbose_name="Categoria",
    )
    name = models.CharField("Nome", max_length=100)
    slug = models.SlugField(max_length=120, unique=True)
    description = models.TextField("Descrição", max_length=1000, blank=True)
    composition = models.CharField("Composição", max_length=160, blank=True)
    price = models.DecimalField(
        "Preço do par",
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    is_active = models.BooleanField("Aparece no site", default=True)
    is_featured = models.BooleanField("Destaque na página inicial", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_featured", "-created_at", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(price__gt=0), name="product_price_positive"),
        ]

    def __str__(self) -> str:
        return self.name

    def get_absolute_url(self) -> str:
        return reverse("catalog:product", args=[self.slug])


class Colorway(models.Model):
    class Pattern(models.TextChoices):
        PLAIN = "plain", "Lisa"
        STRIPES = "stripes", "Listras no cano"
        BLOCKS = "blocks", "Calcanhar e ponta coloridos"
        ARGYLE = "argyle", "Losangos"
        DOTS = "dots", "Bolinhas"

    class Height(models.TextChoices):
        LOW = "low", "Cano curto"
        MID = "mid", "Cano médio"
        HIGH = "high", "Cano longo"

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="colorways")
    name = models.CharField("Cor", max_length=60)
    base_color = models.CharField("Cor principal", max_length=7, validators=[hex_color_validator])
    accent_color = models.CharField("Cor do detalhe", max_length=7, validators=[hex_color_validator])
    pattern = models.CharField("Estampa", max_length=10, choices=Pattern, default=Pattern.PLAIN)
    height = models.CharField("Altura", max_length=4, choices=Height, default=Height.MID)
    photo = models.ImageField("Foto", upload_to="products/", blank=True)
    position = models.PositiveSmallIntegerField("Ordem", default=0)

    class Meta:
        ordering = ["position", "id"]
        constraints = [
            models.UniqueConstraint(fields=["product", "name"], name="colorway_unique_per_product"),
        ]

    def __str__(self) -> str:
        return f"{self.product} {self.name}"


class Variant(models.Model):
    class Size(models.TextChoices):
        KIDS = "28-33", "28 ao 33"
        SMALL = "34-38", "34 ao 38"
        MEDIUM = "39-43", "39 ao 43"
        LARGE = "44-48", "44 ao 48"

    colorway = models.ForeignKey(Colorway, on_delete=models.CASCADE, related_name="variants")
    size = models.CharField("Tamanho", max_length=5, choices=Size)
    stock = models.PositiveIntegerField("Estoque", default=0)

    class Meta:
        ordering = ["size"]
        constraints = [
            models.UniqueConstraint(fields=["colorway", "size"], name="variant_unique_size"),
        ]

    def __str__(self) -> str:
        return f"{self.colorway} {self.size}"

    @property
    def is_available(self) -> bool:
        return self.stock > 0
