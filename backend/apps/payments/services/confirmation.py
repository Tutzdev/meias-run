import logging
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from django.conf import settings
from django.db import transaction

from apps.orders.models import Order
from apps.orders.services import lifecycle
from apps.payments.models import Checkout, Payment
from apps.payments.services.gateway import PaymentState, ProviderOrder, ProviderPayment
from apps.payments.services.provider import current_gateway

logger = logging.getLogger(__name__)

CURRENCY = "BRL"

STORED_STATUS = {
    PaymentState.PENDING: Payment.Status.PENDING,
    PaymentState.REJECTED: Payment.Status.REJECTED,
    PaymentState.APPROVED: Payment.Status.APPROVED,
    PaymentState.REFUNDED: Payment.Status.REFUNDED,
    PaymentState.PARTIALLY_REFUNDED: Payment.Status.REFUNDED,
    PaymentState.CHARGED_BACK: Payment.Status.REFUNDED,
}

STATUS_PROGRESS = [
    Payment.Status.PENDING,
    Payment.Status.REJECTED,
    Payment.Status.APPROVED,
    Payment.Status.REFUNDED,
]

REVERSAL_REASONS = {
    PaymentState.REFUNDED: "O pagamento foi devolvido no Mercado Pago.",
    PaymentState.PARTIALLY_REFUNDED: "Parte do pagamento foi devolvida no Mercado Pago.",
    PaymentState.CHARGED_BACK: "O cliente contestou o pagamento no Mercado Pago.",
}

WRONG_ORDER = "O Mercado Pago devolveu um pagamento de outro pedido. Confira antes de entregar."
WRONG_ENVIRONMENT = "Pagamento de um ambiente diferente (teste ou produção). O pedido não foi marcado como pago."
WRONG_CURRENCY = "Pagamento em moeda diferente de real. O pedido não foi marcado como pago."
PAID_TWICE = "Este pedido recebeu dois pagamentos. Confira no Mercado Pago e devolva um deles."
NOT_PAYABLE = "Chegou um pagamento para um pedido que não pode mais ser pago. Confira no Mercado Pago."


def sync_reference(reference: str, now: datetime) -> None:
    provider_order = current_gateway().fetch_order(reference)

    try:
        order_id = UUID(provider_order.external_reference)
    except ValueError:
        logger.warning("payment_unknown_order reference=%s", reference)
        return

    _apply(order_id, provider_order, now)


def sync_checkout(checkout: Checkout, now: datetime) -> ProviderOrder:
    provider_order = current_gateway().fetch_order(checkout.provider_reference)

    if provider_order.external_reference != str(checkout.order_id):
        _flag(checkout.order_id, WRONG_ORDER, provider_order.reference)
        return provider_order

    _apply(checkout.order_id, provider_order, now)
    return provider_order


@transaction.atomic
def _apply(order_id: UUID, provider_order: ProviderOrder, now: datetime) -> None:
    order = Order.objects.select_for_update().filter(id=order_id).first()

    if order is None:
        logger.warning("payment_unknown_order reference=%s", provider_order.reference)
        return

    for payment in provider_order.payments:
        _apply_payment(order, provider_order, payment, now)


def _apply_payment(
    order: Order,
    provider_order: ProviderOrder,
    payment: ProviderPayment,
    now: datetime,
) -> None:
    status = STORED_STATUS[payment.state]

    if not _moves_forward(payment.id, status):
        return

    if payment.state is PaymentState.APPROVED:
        mismatch = _find_mismatch(order, provider_order, payment)

        if mismatch:
            _flag(order.id, mismatch, payment.id)
            return

    Payment.objects.update_or_create(
        provider_payment_id=payment.id,
        defaults={"order": order, "status": status, "method": payment.method, "amount": payment.amount},
    )

    if payment.state is PaymentState.APPROVED:
        _confirm(order.id, payment.id, now)
    elif payment.state in REVERSAL_REASONS:
        _flag(order.id, REVERSAL_REASONS[payment.state], payment.id)


def _moves_forward(payment_id: str, status: Payment.Status) -> bool:
    current = Payment.objects.filter(provider_payment_id=payment_id).values_list("status", flat=True).first()

    if current is None:
        return True

    return STATUS_PROGRESS.index(status) > STATUS_PROGRESS.index(Payment.Status(current))


def _find_mismatch(order: Order, provider_order: ProviderOrder, payment: ProviderPayment) -> str | None:
    if provider_order.is_live != settings.MERCADOPAGO_LIVE_MODE:
        return WRONG_ENVIRONMENT

    if provider_order.currency != CURRENCY:
        return WRONG_CURRENCY

    for amount in (provider_order.total, payment.amount, payment.paid_amount):
        if amount != order.total:
            return f"Pagamento de {_reais(amount)} em um pedido de {_reais(order.total)}. Confira no Mercado Pago."

    return None


def _confirm(order_id: UUID, payment_id: str, now: datetime) -> None:
    if Order.objects.filter(id=order_id, paid_at__isnull=False).exists():
        _flag(order_id, PAID_TWICE, payment_id)
        return

    try:
        with transaction.atomic():
            lifecycle.mark_paid(order_id, now)
    except lifecycle.InvalidTransition:
        _flag(order_id, NOT_PAYABLE, payment_id)
        return

    logger.info("payment_confirmed order=%s payment=%s", order_id, payment_id)


def _flag(order_id: UUID, reason: str, provider_id: str) -> None:
    logger.warning("payment_needs_attention order=%s provider_id=%s reason=%s", order_id, provider_id, reason)
    lifecycle.flag_attention(order_id, reason)


def _reais(amount: Decimal) -> str:
    return f"R$ {amount:.2f}".replace(".", ",")
