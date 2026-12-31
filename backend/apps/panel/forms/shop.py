import re

from django import forms

from apps.orders.services.phone import COUNTRY_CODE, InvalidPhone, normalize_mobile
from apps.panel.services.shop import PLACEHOLDER_NUMBER, missing_to_open
from apps.store.models import MeetingPoint, StoreSettings

STORED_PHONE_PATTERN = re.compile(r"\d{12,13}")
CPF_PATTERN = re.compile(r"(\d{3})(\d{3})(\d{3})(\d{2})")
CNPJ_PATTERN = re.compile(r"([0-9A-Z]{2})([0-9A-Z]{3})([0-9A-Z]{3})([0-9A-Z]{4})(\d{2})")


def format_phone(number: str) -> str:
    local = number.removeprefix(COUNTRY_CODE)
    return f"({local[:2]}) {local[2:-4]}-{local[-4:]}"


class PhoneField(forms.CharField):
    widget = forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "tel", "placeholder": "(24) 90000-0000"})

    def prepare_value(self, value: str | None) -> str | None:
        if value and STORED_PHONE_PATTERN.fullmatch(value):
            return "" if value == PLACEHOLDER_NUMBER else format_phone(value)

        return value

    def to_python(self, value: str | None) -> str:
        typed = super().to_python(value)

        if not typed:
            return typed

        try:
            return normalize_mobile(typed)
        except InvalidPhone as error:
            raise forms.ValidationError("Confira o número. Ele precisa ter o DDD, como (24) 90000-0000.") from error


class StoreForm(forms.ModelForm):
    whatsapp_number = PhoneField(label="WhatsApp que recebe os pedidos", max_length=25)

    class Meta:
        model = StoreSettings
        fields = ["whatsapp_number", "notice", "seller_name", "seller_document", "seller_address", "seller_email"]

    def clean_seller_document(self) -> str:
        typed = self.cleaned_data["seller_document"]
        document = re.sub(r"[^0-9A-Z]", "", typed.upper())

        if not typed:
            return ""

        if cpf := CPF_PATTERN.fullmatch(document):
            return "{}.{}.{}-{}".format(*cpf.groups())

        if cnpj := CNPJ_PATTERN.fullmatch(document):
            return "{}.{}.{}/{}-{}".format(*cnpj.groups())

        raise forms.ValidationError("Confira o número. O CPF tem 11 números e o CNPJ tem 14.")

    def clean(self) -> dict[str, object]:
        cleaned = super().clean()

        if self.instance.accepting_orders and not self.errors:
            self._keep_open_shop_complete(cleaned)

        return cleaned

    def _keep_open_shop_complete(self, cleaned: dict[str, object]) -> None:
        missing = missing_to_open(StoreSettings(**cleaned))

        if missing:
            raise forms.ValidationError(f"A loja está aberta, então não dá para deixar vazio: {', '.join(missing)}.")


class MeetingPointForm(forms.ModelForm):
    class Meta:
        model = MeetingPoint
        fields = ["name", "details", "is_active"]
        help_texts = {"details": "Exemplo: sábado de manhã. Pode deixar vazio."}
