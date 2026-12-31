import logging
from uuid import UUID

from django.conf import settings
from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.orders.models import Order
from apps.payments.forms import PayerEmailForm
from apps.payments.models import Checkout
from apps.payments.services.checkout import (
    OrderNotPayable,
    PayerEmailRequired,
    PaymentDisabled,
    ensure_payable,
    start_checkout,
)
from apps.payments.services.confirmation import sync_checkout, sync_reference
from apps.payments.services.gateway import GatewayError, ReferenceNotFound
from apps.payments.services.provider import provider_configured
from apps.payments.services.signature import is_authentic

logger = logging.getLogger(__name__)

WEBHOOK_MAX_BYTES = 64 * 1024
ORDER_TOPIC = "order"

PAYMENT_DISABLED = "O pagamento pelo site está desligado agora. Combine o pagamento no WhatsApp."
ORDER_NOT_PAYABLE = "Este pedido não está esperando pagamento pelo site."
PROVIDER_FAILED = "Não deu para abrir o Mercado Pago agora. Tente de novo ou combine o pagamento no WhatsApp."
STILL_PENDING = "O Mercado Pago ainda não confirmou o pagamento. Quando confirmar, o pedido muda para pago."


@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def start(request: HttpRequest, order_id: UUID) -> HttpResponse:
    order = get_object_or_404(Order, id=order_id)

    try:
        if request.method == "POST":
            return _open_checkout(request, order)

        ensure_payable(order, timezone.now())
        return _ask_email(request, order, PayerEmailForm())
    except PaymentDisabled:
        messages.error(request, PAYMENT_DISABLED)
    except OrderNotPayable:
        messages.info(request, ORDER_NOT_PAYABLE)
    except GatewayError as error:
        logger.warning("payment_start_failed order=%s error=%s", order.id, type(error).__name__)
        messages.error(request, PROVIDER_FAILED)

    return redirect(order)


@never_cache
@require_GET
def payment_return(request: HttpRequest, order_id: UUID) -> HttpResponse:
    order = get_object_or_404(Order, id=order_id)
    checkout = Checkout.objects.filter(order=order).first()

    if checkout and order.paid_at is None and provider_configured():
        _refresh(checkout)

    order.refresh_from_db()

    if order.status == Order.Status.AWAITING_PAYMENT:
        messages.info(request, STILL_PENDING)

    return redirect(order)


@csrf_exempt
@require_POST
def webhook(request: HttpRequest) -> HttpResponse:
    if not provider_configured():
        return HttpResponse(status=404)

    if int(request.META.get("CONTENT_LENGTH") or 0) > WEBHOOK_MAX_BYTES:
        return HttpResponse(status=413)

    if settings.MERCADOPAGO_LIVE_MODE and not settings.MERCADOPAGO_WEBHOOK_SECRET:
        logger.error("payment_webhook_without_secret: set MERCADOPAGO_WEBHOOK_SECRET")
        return HttpResponse(status=503)

    reference = request.GET.get("data.id", "")

    if settings.MERCADOPAGO_WEBHOOK_SECRET and not _is_signed(request, reference):
        logger.warning("payment_webhook_bad_signature")
        return HttpResponse(status=401)

    if request.GET.get("type") != ORDER_TOPIC:
        return HttpResponse()

    return _process_notification(reference)


def _open_checkout(request: HttpRequest, order: Order) -> HttpResponse:
    form = PayerEmailForm(request.POST if "email" in request.POST else None)

    if form.is_bound and not form.is_valid():
        return _ask_email(request, order, form)

    email = form.cleaned_data["email"] if form.is_bound else ""

    try:
        return redirect(start_checkout(order, email))
    except PayerEmailRequired:
        return _ask_email(request, order, PayerEmailForm())


def _ask_email(request: HttpRequest, order: Order, form: PayerEmailForm) -> HttpResponse:
    return render(request, "payments/payer_email.html", {"order": order, "form": form})


def _refresh(checkout: Checkout) -> None:
    try:
        sync_checkout(checkout, timezone.now())
    except GatewayError as error:
        logger.warning("payment_return_unverified order=%s error=%s", checkout.order_id, type(error).__name__)


def _is_signed(request: HttpRequest, reference: str) -> bool:
    return is_authentic(
        settings.MERCADOPAGO_WEBHOOK_SECRET,
        request.headers.get("x-signature", ""),
        request.headers.get("x-request-id", ""),
        reference,
    )


def _process_notification(reference: str) -> HttpResponse:
    try:
        sync_reference(reference, timezone.now())
    except ReferenceNotFound:
        logger.info("payment_webhook_ignored: unknown reference")
    except GatewayError as error:
        logger.warning("payment_webhook_retry reference=%s error=%s", reference, type(error).__name__)
        return HttpResponse(status=503)

    return HttpResponse()
