from django.conf import settings

from apps.orders.models import Order


def online_payment_enabled() -> bool:
    return settings.MERCADOPAGO_ENABLED and bool(settings.MERCADOPAGO_ACCESS_TOKEN)


def available_methods() -> list[Order.PaymentMethod]:
    if online_payment_enabled():
        return [Order.PaymentMethod.ONLINE, Order.PaymentMethod.ARRANGED]

    return [Order.PaymentMethod.ARRANGED]
