from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models

SETTINGS_ID = 1
CPF_DIGITS = 11

whatsapp_number_validator = RegexValidator(
    regex=r"^55\d{10,11}$",
    message="Use só números, com 55 e o DDD. Exemplo: 5524900000000.",
)


class StoreSettings(models.Model):
    whatsapp_number = models.CharField("WhatsApp da loja", max_length=13, validators=[whatsapp_number_validator])
    accepting_orders = models.BooleanField("Loja aberta para pedidos", default=False)
    notice = models.CharField("Aviso no topo do site", max_length=140, blank=True)
    seller_name = models.CharField("Nome do vendedor", max_length=120, blank=True)
    seller_document = models.CharField("CPF ou CNPJ", max_length=18, blank=True)
    seller_address = models.CharField("Endereço de contato", max_length=200, blank=True)
    seller_email = models.EmailField("E-mail de contato", blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return "Configurações da loja"

    @property
    def document_label(self) -> str:
        digits = sum(character.isdigit() for character in self.seller_document)
        return "CPF" if digits == CPF_DIGITS else "CNPJ"

    @classmethod
    def load(cls) -> "StoreSettings":
        store, _ = cls.objects.get_or_create(
            id=SETTINGS_ID,
            defaults={"whatsapp_number": settings.STORE_WHATSAPP_NUMBER},
        )
        return store


class MeetingPoint(models.Model):
    name = models.CharField("Lugar", max_length=80)
    details = models.CharField("Dia e horário", max_length=140, blank=True)
    is_active = models.BooleanField("Aparece no site", default=True)
    position = models.PositiveSmallIntegerField("Ordem", default=0)

    class Meta:
        ordering = ["position", "name"]

    def __str__(self) -> str:
        return self.name
