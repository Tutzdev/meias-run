import logging
from datetime import datetime, timedelta

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from apps.orders.models import Order
from apps.orders.services.payment_options import online_payment_enabled
from apps.payments.models import Checkout
from apps.payments.services.confirmation import sync_checkout
from apps.payments.services.gateway import CheckoutRequest, CheckoutState, GatewayRejected, ProviderCheckout
from apps.payments.services.provider import current_gateway

logger = logging.getLogger(__name__)

ONE_MINUTE = timedelta(minutes=1)


class PaymentDisabled(Exception):
    pass


class OrderNotPayable(Exception):
    pass


class PayerEmailRequired(Exception):
    pass


def ensure_payable(order: Order, now: datetime) -> None:
    if not online_payment_enabled():
        raise PaymentDisabled

    if order.payment_method != Order.PaymentMethod.ONLINE or order.status != Order.Status.AWAITING_PAYMENT:
        raise OrderNotPayable

    if _minutes_left(order, now) < 1:
        raise OrderNotPayable


def start_checkout(order: Order, payer_email: str = "") -> str:
    now = timezone.now()
    ensure_payable(order, now)

    current = Checkout.objects.filter(order=order).first()

    if current and _still_open(current, now):
        return current.redirect_url

    if not payer_email:
        raise PayerEmailRequired

    created = current_gateway().create_checkout(
        CheckoutRequest(
            order=order,
            payer_email=payer_email,
            return_url=settings.SITE_URL + reverse("payments:return", args=[order.id]),
            minutes_to_pay=_minutes_left(order, now),
        )
    )

    if created.is_live != settings.MERCADOPAGO_LIVE_MODE:
        logger.error("payment_environment_mismatch: the token does not match MERCADOPAGO_LIVE_MODE")
        raise GatewayRejected("Token and MERCADOPAGO_LIVE_MODE disagree.")

    return _save(order, created, replaced=current)


def _still_open(checkout: Checkout, now: datetime) -> bool:
    state = sync_checkout(checkout, now).state

    if state is CheckoutState.PAID:
        raise OrderNotPayable

    return state is CheckoutState.OPEN


def _save(order: Order, created: ProviderCheckout, replaced: Checkout | None) -> str:
    values = {"provider_reference": created.reference, "redirect_url": created.redirect_url}

    if replaced:
        Checkout.objects.filter(order=order, provider_reference=replaced.provider_reference).update(**values)
    else:
        Checkout.objects.get_or_create(order=order, defaults=values)

    return Checkout.objects.get(order=order).redirect_url


def _minutes_left(order: Order, now: datetime) -> int:
    if order.reserved_until is None:
        return 0

    return (order.reserved_until - now) // ONE_MINUTE
