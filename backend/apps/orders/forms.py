from uuid import uuid4

from django import forms

from apps.orders.models import Order
from apps.orders.services.payment_options import available_methods
from apps.orders.services.phone import InvalidPhone, normalize_mobile
from apps.orders.services.placement import CheckoutData
from apps.store.models import MeetingPoint

Fulfillment = Order.Fulfillment

PHONE_INPUT_LENGTH = 30
MEETUP_FIELDS = ("meeting_point", "location_note")


def _max_length(field_name: str) -> int:
    return Order._meta.get_field(field_name).max_length


class MeetingPointField(forms.ModelChoiceField):
    def label_from_instance(self, point: MeetingPoint) -> str:
        return f"{point.name} ({point.details})" if point.details else point.name


class CheckoutForm(forms.Form):
    checkout_key = forms.UUIDField(widget=forms.HiddenInput(attrs={"autocomplete": "off"}), initial=uuid4)
    shown_total = forms.DecimalField()
    customer_name = forms.CharField(
        label="Seu nome",
        max_length=_max_length("customer_name"),
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
        error_messages={"required": "Conte seu nome para o vendedor saber quem é."},
    )
    customer_phone = forms.CharField(
        label="Seu WhatsApp",
        max_length=PHONE_INPUT_LENGTH,
        help_text="Com DDD. É por ele que o vendedor combina tudo com você.",
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel", "inputmode": "tel"}),
        error_messages={"required": "Informe seu WhatsApp com DDD."},
    )
    fulfillment = forms.ChoiceField(
        label="Como você quer receber?",
        choices=Fulfillment.choices,
        initial=Fulfillment.PICKUP,
        widget=forms.RadioSelect,
        error_messages={"required": "Escolha como quer receber."},
    )
    meeting_point = MeetingPointField(
        label="Onde",
        queryset=MeetingPoint.objects.none(),
        required=False,
        empty_label="Outro lugar",
        error_messages={"invalid_choice": "Esse lugar não está mais disponível. Escolha outro."},
    )
    location_note = forms.CharField(
        label="Bairro ou ponto de referência",
        max_length=_max_length("location_note"),
        required=False,
        help_text="O lugar, o dia e a hora são combinados no WhatsApp.",
    )
    payment_method = forms.ChoiceField(
        label="Pagamento",
        widget=forms.RadioSelect,
        error_messages={
            "required": "Escolha como quer pagar.",
            "invalid_choice": "Essa forma de pagamento não está disponível agora. Escolha outra.",
        },
    )
    customer_note = forms.CharField(
        label="Observação (opcional)",
        max_length=_max_length("customer_note"),
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    accept_terms = forms.BooleanField(
        error_messages={"required": "Para fazer o pedido, aceite os termos de uso e a política de privacidade."},
    )

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, use_required_attribute=False, **kwargs)
        methods = available_methods()
        points = MeetingPoint.objects.filter(is_active=True)

        self.fields["payment_method"].choices = [(method.value, method.label) for method in methods]
        self.fields["payment_method"].initial = methods[0].value
        self.fields["meeting_point"].queryset = points

        if not points.exists():
            del self.fields["meeting_point"]

    @property
    def was_tampered(self) -> bool:
        return self.has_error("checkout_key") or self.has_error("shown_total")

    def clean_customer_name(self) -> str:
        return " ".join(self.cleaned_data["customer_name"].split())

    def clean_location_note(self) -> str:
        return " ".join(self.cleaned_data["location_note"].split())

    def clean_customer_note(self) -> str:
        return "\n".join(self.cleaned_data["customer_note"].splitlines())

    def clean_customer_phone(self) -> str:
        try:
            return normalize_mobile(self.cleaned_data["customer_phone"])
        except InvalidPhone as error:
            raise forms.ValidationError("Confira o número: DDD e os 9 dígitos do celular.") from error

    def clean(self) -> dict[str, object]:
        cleaned = super().clean()

        if cleaned.get("fulfillment") != Fulfillment.MEETUP:
            self._forget_meetup()
            return cleaned | {"meeting_point": None, "location_note": ""}

        has_error = any(self.has_error(name) for name in MEETUP_FIELDS)

        if not has_error and not any(cleaned.get(name) for name in MEETUP_FIELDS):
            self.add_error("location_note", "Diga um bairro ou ponto de referência para combinar a entrega.")

        return cleaned

    def _forget_meetup(self) -> None:
        for name in MEETUP_FIELDS:
            self.errors.pop(name, None)

    def to_checkout_data(self) -> CheckoutData:
        cleaned = self.cleaned_data

        return CheckoutData(
            checkout_key=cleaned["checkout_key"],
            customer_name=cleaned["customer_name"],
            customer_phone=cleaned["customer_phone"],
            fulfillment=cleaned["fulfillment"],
            payment_method=cleaned["payment_method"],
            meeting_point=cleaned.get("meeting_point"),
            location_note=cleaned["location_note"],
            customer_note=cleaned["customer_note"],
        )
