from dataclasses import dataclass
from decimal import Decimal
from enum import Enum, auto
from typing import Protocol

from apps.orders.models import Order


class GatewayError(Exception):
    pass


class GatewayUnavailable(GatewayError):
    pass


class GatewayRejected(GatewayError):
    pass


class InvalidGatewayResponse(GatewayError):
    pass


class ReferenceNotFound(GatewayError):
    pass


class CheckoutState(Enum):
    OPEN = auto()
    PAID = auto()
    CLOSED = auto()


class PaymentState(Enum):
    PENDING = auto()
    APPROVED = auto()
    REJECTED = auto()
    REFUNDED = auto()
    PARTIALLY_REFUNDED = auto()
    CHARGED_BACK = auto()


@dataclass(frozen=True)
class CheckoutRequest:
    order: Order
    payer_email: str
    return_url: str
    minutes_to_pay: int


@dataclass(frozen=True)
class ProviderCheckout:
    reference: str
    redirect_url: str
    is_live: bool


@dataclass(frozen=True)
class ProviderPayment:
    id: str
    state: PaymentState
    amount: Decimal
    paid_amount: Decimal
    method: str


@dataclass(frozen=True)
class ProviderOrder:
    reference: str
    state: CheckoutState
    external_reference: str
    total: Decimal
    currency: str
    is_live: bool
    payments: tuple[ProviderPayment, ...]


class PaymentGateway(Protocol):
    def create_checkout(self, request: CheckoutRequest) -> ProviderCheckout: ...

    def fetch_order(self, reference: str) -> ProviderOrder: ...
