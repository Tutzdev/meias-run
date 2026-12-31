import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import requests

from apps.orders.models import OrderItem
from apps.payments.services.gateway import (
    CheckoutRequest,
    CheckoutState,
    GatewayRejected,
    GatewayUnavailable,
    InvalidGatewayResponse,
    PaymentState,
    ProviderCheckout,
    ProviderOrder,
    ProviderPayment,
    ReferenceNotFound,
)

logger = logging.getLogger(__name__)

ORDERS_URL = "https://api.mercadopago.com/v1/orders"
ORDER_ID_PATTERN = re.compile(r"ORD[0-9A-Z]{10,60}")
TEST_ORDER_PREFIX = "ORDTST"
CHECKOUT_DOMAINS = ("mercadopago.com", "mercadopago.com.br")
STATEMENT_DESCRIPTOR = "MEIAS RUN"
BOLETO_TYPE = "ticket"
MAX_INSTALLMENTS = 1
MINIMUM_PIX_MINUTES = 30
ITEM_TITLE_LENGTH = 256

RETRYABLE_STATUSES = {
    requests.codes.request_timeout,
    requests.codes.locked,
    requests.codes.too_many_requests,
}

CHECKOUT_STATES = {
    "processed": CheckoutState.PAID,
    "refunded": CheckoutState.PAID,
    "charged_back": CheckoutState.PAID,
    "failed": CheckoutState.CLOSED,
    "canceled": CheckoutState.CLOSED,
    "expired": CheckoutState.CLOSED,
}

PAYMENT_STATES = {
    "failed": PaymentState.REJECTED,
    "canceled": PaymentState.REJECTED,
    "expired": PaymentState.REJECTED,
    "refunded": PaymentState.REFUNDED,
    "charged_back": PaymentState.CHARGED_BACK,
}

PROCESSED_PAYMENT_STATES = {
    "accredited": PaymentState.APPROVED,
    "partially_refunded": PaymentState.PARTIALLY_REFUNDED,
}

METHOD_NAMES = {
    "pix": "Pix",
    "credit_card": "Cartão de crédito",
    "debit_card": "Cartão de débito",
    "account_money": "Saldo do Mercado Pago",
}


@dataclass(frozen=True)
class MercadoPagoGateway:
    access_token: str = field(repr=False)
    timeout_seconds: int

    def create_checkout(self, request: CheckoutRequest) -> ProviderCheckout:
        body = self._send(
            "POST",
            ORDERS_URL,
            json=_order_payload(request),
            headers={"X-Idempotency-Key": str(uuid4())},
        )

        try:
            reference, redirect_url = str(body["id"]), str(body["checkout_url"])
        except KeyError as error:
            raise InvalidGatewayResponse("Checkout response without the expected fields.") from error

        if not is_order_id(reference) or not _is_checkout_url(redirect_url):
            raise InvalidGatewayResponse("Checkout response with an unexpected id or URL.")

        return ProviderCheckout(reference=reference, redirect_url=redirect_url, is_live=_is_live(reference))

    def fetch_order(self, reference: str) -> ProviderOrder:
        if not is_order_id(reference):
            raise ReferenceNotFound("Malformed order id.")

        body = self._send("GET", f"{ORDERS_URL}/{reference}")

        try:
            return _parse_order(body)
        except (AttributeError, KeyError, TypeError, InvalidOperation) as error:
            raise InvalidGatewayResponse("Order response without the expected fields.") from error

    def _send(
        self,
        method: str,
        url: str,
        json: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        try:
            response = requests.request(
                method,
                url,
                json=json,
                headers={"Authorization": f"Bearer {self.access_token}", **(headers or {})},
                timeout=self.timeout_seconds,
                allow_redirects=False,
            )
        except requests.RequestException as error:
            logger.warning("payment_gateway_unreachable method=%s error=%s", method, type(error).__name__)
            raise GatewayUnavailable(type(error).__name__) from None

        _raise_for_status(method, response)

        try:
            body = response.json()
        except ValueError:
            raise InvalidGatewayResponse("Response is not JSON.") from None

        if not isinstance(body, dict):
            raise InvalidGatewayResponse("Response is not a JSON object.")

        return body


def is_order_id(value: str) -> bool:
    return ORDER_ID_PATTERN.fullmatch(value) is not None


def _raise_for_status(method: str, response: requests.Response) -> None:
    status = response.status_code

    if status in (requests.codes.ok, requests.codes.created):
        return

    if status == requests.codes.not_found:
        raise ReferenceNotFound("Order not found at the provider.")

    logger.warning("payment_gateway_error method=%s status=%s codes=%s", method, status, _error_codes(response))

    if status >= requests.codes.internal_server_error or status in RETRYABLE_STATUSES:
        raise GatewayUnavailable(f"HTTP {status}")

    raise GatewayRejected(f"HTTP {status}")


def _error_codes(response: requests.Response) -> list[str]:
    try:
        return [str(error["code"]) for error in response.json()["errors"]]
    except (KeyError, TypeError, ValueError):
        return []


def _order_payload(request: CheckoutRequest) -> dict[str, Any]:
    order = request.order

    return {
        "type": "online",
        "processing_mode": "manual",
        "capture_mode": "automatic_async",
        "external_reference": str(order.id),
        "description": f"Pedido {order.code}",
        "total_amount": _money(order.total),
        "expiration_time": _minutes(request.minutes_to_pay),
        "payer": {"email": request.payer_email},
        "items": [_item_payload(item) for item in order.items.all()],
        "config": {
            "statement_descriptor": STATEMENT_DESCRIPTOR,
            "default_payment_due_date": _minutes(max(request.minutes_to_pay, MINIMUM_PIX_MINUTES)),
            "online": {
                "success_url": request.return_url,
                "pending_url": request.return_url,
                "failure_url": request.return_url,
                "auto_return": "approved",
            },
            "payment_method": {
                "not_allowed_types": [BOLETO_TYPE],
                "max_installments": MAX_INSTALLMENTS,
            },
        },
    }


def _item_payload(item: OrderItem) -> dict[str, Any]:
    title = f"{item.product_name}, {item.color_name}, {item.size}"

    return {
        "title": title[:ITEM_TITLE_LENGTH],
        "quantity": item.quantity,
        "unit_price": _money(item.unit_price),
    }


def _parse_order(body: dict[str, Any]) -> ProviderOrder:
    reference = str(body["id"])
    transactions = body.get("transactions") or {}

    return ProviderOrder(
        reference=reference,
        state=CHECKOUT_STATES.get(body["status"], CheckoutState.OPEN),
        external_reference=str(body.get("external_reference", "")),
        total=Decimal(body["total_amount"]),
        currency=str(body.get("currency", "")),
        is_live=_is_live(reference),
        payments=tuple(_parse_payment(payment) for payment in transactions.get("payments") or []),
    )


def _parse_payment(body: dict[str, Any]) -> ProviderPayment:
    method = body.get("payment_method") or {}
    amount = Decimal(body["amount"])

    return ProviderPayment(
        id=str(body["id"]),
        state=_payment_state(body["status"], body.get("status_detail", "")),
        amount=amount,
        paid_amount=Decimal(body.get("paid_amount", amount)),
        method=_method_name(str(method.get("id", "")), str(method.get("type", ""))),
    )


def _payment_state(status: str, detail: str) -> PaymentState:
    if status == "processed":
        return PROCESSED_PAYMENT_STATES.get(detail, PaymentState.PENDING)

    return PAYMENT_STATES.get(status, PaymentState.PENDING)


def _method_name(method_id: str, method_type: str) -> str:
    return METHOD_NAMES.get(method_id) or METHOD_NAMES.get(method_type) or method_id


def _is_live(reference: str) -> bool:
    return not reference.startswith(TEST_ORDER_PREFIX)


def _is_checkout_url(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or ""

    return parts.scheme == "https" and any(host == domain or host.endswith(f".{domain}") for domain in CHECKOUT_DOMAINS)


def _money(amount: Decimal) -> str:
    return f"{amount:.2f}"


def _minutes(minutes: int) -> str:
    return f"PT{minutes}M"
