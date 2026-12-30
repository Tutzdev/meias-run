from django.conf import settings

from orders.models import Order


def online_payment_enabled() -> bool:
    return settings.MERCADOPAGO_ENABLED and bool(settings.MERCADOPAGO_ACCESS_TOKEN)


def start_checkout(order: Order) -> str:
    raise NotImplementedError
