from django.conf import settings

from apps.payments.services.gateway import PaymentGateway
from apps.payments.services.mercadopago import MercadoPagoGateway


def provider_configured() -> bool:
    return bool(settings.MERCADOPAGO_ACCESS_TOKEN)


def current_gateway() -> PaymentGateway:
    return MercadoPagoGateway(
        access_token=settings.MERCADOPAGO_ACCESS_TOKEN,
        timeout_seconds=settings.MERCADOPAGO_TIMEOUT_SECONDS,
    )
