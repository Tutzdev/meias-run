from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from django import forms
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.forms.boundfield import BoundField

from apps.catalog.models import Category, Colorway, Product, Variant
from apps.panel.forms.fields import PhotoField, PriceField, ShownStockField, StockField
from apps.panel.services.products import ColorwayDraft, SizeStock
from apps.panel.services.stock import StockEdit

MAX_COLORWAYS = 12
COLORWAY_PREFIX = "cores"
DEFAULT_BASE_COLOR = "#1f3fd6"
DEFAULT_ACCENT_COLOR = "#ffc83d"


@dataclass(frozen=True)
class SizeRow:
    label: str
    stock: BoundField
    shown: BoundField
    variant: Variant | None


class ProductForm(forms.ModelForm):
    category = forms.ModelChoiceField(
        Category.objects.all(),
        label="Categoria",
        required=False,
        empty_label="Criar uma categoria nova",
    )
    new_category = forms.CharField(label="Nome da categoria nova", max_length=60, required=False)
    price = PriceField(label="Preço do par, em reais")

    class Meta:
        model = Product
        fields = ["name", "price", "category", "description", "composition", "is_featured", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}
        labels = {"composition": "Do que é feita"}
        help_texts = {
            "description": "Opcional.",
            "composition": "Opcional. Copie da etiqueta.",
        }

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)

        if not self.instance.pk:
            self.initial["category"] = self.initial["category"] or Category.objects.first()

    def clean(self) -> dict[str, object]:
        cleaned = super().clean()

        if cleaned.get("category"):
            cleaned["new_category"] = ""
        elif not cleaned.get("new_category") and "category" not in self.errors:
            self.add_error("new_category", "Escolha uma categoria ou escreva o nome de uma nova.")

        return cleaned


def copied_product(source: Product) -> dict[str, object]:
    return {name: getattr(source, name) for name in ("price", "category", "description", "composition")}


def copied_colorway(source: Product) -> dict[str, object]:
    colorway = source.colorways.first()
    return {"pattern": colorway.pattern, "height": colorway.height} if colorway else {}


class SockForm(forms.ModelForm):
    base_color = forms.CharField(label="Cor principal", initial=DEFAULT_BASE_COLOR, widget=forms.ColorInput)
    accent_color = forms.CharField(label="Cor do detalhe", initial=DEFAULT_ACCENT_COLOR, widget=forms.ColorInput)

    class Meta:
        model = Colorway
        fields = ["base_color", "accent_color", "pattern", "height"]


class ColorwayForm(SockForm):
    photo = PhotoField(label="Foto", required=False)

    class Meta(SockForm.Meta):
        fields = ["name", *SockForm.Meta.fields, "photo"]
        labels = {"name": "Nome da cor"}

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self._variants = self._load_variants()

        for size in Variant.Size:
            variant = self._variants.get(size)
            stock = variant.stock if variant else None
            self.fields[_stock_name(size)] = StockField(label=size.label, initial=stock, required=False)
            self.fields[_shown_name(size)] = ShownStockField(initial=stock)

    def clean(self) -> dict[str, object]:
        cleaned = super().clean()
        has_stock = any(cleaned.get(_stock_name(size)) is not None for size in Variant.Size)
        has_stock_error = any(_stock_name(size) in self.errors for size in Variant.Size)

        if not has_stock and not has_stock_error:
            raise forms.ValidationError("Preencha a quantidade de pelo menos um tamanho.")

        return cleaned

    def size_rows(self) -> Iterator[SizeRow]:
        for size in Variant.Size:
            yield SizeRow(
                label=size.label,
                stock=self[_stock_name(size)],
                shown=self[_shown_name(size)],
                variant=self._variants.get(size),
            )

    @property
    def preview(self) -> Colorway:
        return Colorway(**{name: self[name].value() for name in SockForm.Meta.fields})

    def draft(self, position: int, removed: bool) -> ColorwayDraft:
        if not self.instance.pk:
            self.instance.position = position

        return ColorwayDraft(
            colorway=self.instance,
            sizes=() if removed else self._sizes(),
            changed=not self.instance.pk or any(name in self.changed_data for name in self._meta.fields),
            removed=removed,
        )

    def _sizes(self) -> tuple[SizeStock, ...]:
        return tuple(
            SizeStock(
                size=size.value,
                shown=self.cleaned_data[_shown_name(size)],
                wanted=self.cleaned_data[_stock_name(size)],
            )
            for size in Variant.Size
        )

    def _load_variants(self) -> dict[str, Variant]:
        return {variant.size: variant for variant in self.instance.variants.all()} if self.instance.pk else {}


class BaseColorwayFormSet(BaseInlineFormSet):
    default_error_messages = {
        "too_few_forms": "A meia precisa ter pelo menos uma cor. Se não quer mais vender, esconda ou apague a meia.",
        "too_many_forms": f"Cada meia pode ter até {MAX_COLORWAYS} cores.",
    }

    def blank_form(self, index: int) -> ColorwayForm:
        form = ColorwayForm(prefix=self.add_prefix(index), use_required_attribute=False)
        self.add_fields(form, index)
        return form

    def drafts(self) -> list[ColorwayDraft]:
        return [
            form.draft(position, removed=form in self.deleted_forms)
            for position, form in enumerate(self.forms)
            if form.instance.pk or (form.has_changed() and form not in self.deleted_forms)
        ]

    def variant_ids(self) -> list[int]:
        return [row.variant.id for form in self.forms for row in form.size_rows() if row.variant]

    def add_fields(self, form: ColorwayForm, index: int | None) -> None:
        super().add_fields(form, index)
        form.fields["DELETE"].label = "Tirar esta cor"


ColorwayFormSet = inlineformset_factory(
    Product,
    Colorway,
    form=ColorwayForm,
    formset=BaseColorwayFormSet,
    extra=0,
    min_num=1,
    max_num=MAX_COLORWAYS,
    absolute_max=MAX_COLORWAYS,
    validate_min=True,
    validate_max=True,
)


class StockForm(forms.Form):
    def __init__(self, variants: Sequence[Variant], *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self._variants = variants

        for variant in variants:
            label = f"{variant.colorway.name}, {variant.get_size_display()}"
            self.fields[f"stock_{variant.id}"] = StockField(label=label, initial=variant.stock)
            self.fields[f"shown_{variant.id}"] = ShownStockField(initial=variant.stock)

    def rows(self) -> Iterator[SizeRow]:
        for variant in self._variants:
            yield SizeRow(
                label=variant.get_size_display(),
                stock=self[f"stock_{variant.id}"],
                shown=self[f"shown_{variant.id}"],
                variant=variant,
            )

    def edits(self) -> list[StockEdit]:
        return [
            StockEdit(
                variant_id=variant.id,
                shown=self.cleaned_data[f"shown_{variant.id}"] or 0,
                wanted=self.cleaned_data[f"stock_{variant.id}"],
            )
            for variant in self._variants
        ]


def _stock_name(size: Variant.Size) -> str:
    return f"stock_{size.name.lower()}"


def _shown_name(size: Variant.Size) -> str:
    return f"shown_{size.name.lower()}"
