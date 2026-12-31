from decimal import Decimal

from django import forms

from apps.panel.services.photos import InvalidPhoto, process_photo

MAX_STOCK = 9999
MIN_PRICE = Decimal("0.01")


class PriceField(forms.DecimalField):
    widget = forms.TextInput(attrs={"inputmode": "decimal", "placeholder": "19,90", "autocomplete": "off"})

    def __init__(self, **kwargs: object) -> None:
        super().__init__(
            localize=True,
            max_digits=8,
            decimal_places=2,
            min_value=MIN_PRICE,
            error_messages={
                "invalid": "Escreva só o valor, como 19,90.",
                "min_value": "O preço precisa ser maior que zero.",
            },
            **kwargs,
        )

    def to_python(self, value: object) -> Decimal | None:
        if isinstance(value, str):
            value = value.replace("R$", "").replace(" ", "")

        return super().to_python(value)


class PhotoField(forms.FileField):
    widget = forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"})

    def clean(self, data: object, initial: object = None) -> object:
        upload = super().clean(data, initial)

        if not data:
            return upload

        try:
            return process_photo(upload)
        except InvalidPhoto as error:
            raise forms.ValidationError(str(error)) from error


class StockField(forms.IntegerField):
    widget = forms.NumberInput(attrs={"inputmode": "numeric", "autocomplete": "off"})

    def __init__(self, **kwargs: object) -> None:
        super().__init__(min_value=0, max_value=MAX_STOCK, **kwargs)


class ShownStockField(forms.IntegerField):
    widget = forms.HiddenInput

    def __init__(self, **kwargs: object) -> None:
        super().__init__(min_value=0, required=False, **kwargs)

    def has_changed(self, initial: object, data: object) -> bool:
        return False
