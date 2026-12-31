from django.conf import settings
from django.contrib import messages
from django.http import HttpRequest

from apps.cart.services.limits import CartChange
from apps.catalog.models import Variant

INVALID_CHOICE = "Escolha o tamanho e a quantidade para continuar."
UNAVAILABLE = "Essa meia não está mais à venda."


def variant_label(variant: Variant) -> str:
    colorway = variant.colorway
    return f"{colorway.product.name} ({colorway.name}, {variant.get_size_display()})"


def notify_added(request: HttpRequest, change: CartChange) -> None:
    if change.is_limited:
        notify_limited(request, change)
        return

    messages.success(request, f"{variant_label(change.variant)} já está no carrinho.")


def notify_limited(request: HttpRequest, change: CartChange) -> None:
    messages.warning(request, _describe_limit(change))


def _describe_limit(change: CartChange) -> str:
    label = variant_label(change.variant)

    if change.limited_by_order:
        return f"Cada pedido vai até {settings.ORDER_MAX_UNITS} pares. Para levar mais, fale com o vendedor."

    if change.quantity == 0:
        return f"{label} esgotou."

    if change.limited_by_stock:
        available = "Só resta 1 par" if change.quantity == 1 else f"Só restam {change.quantity} pares"
        return f"{available} de {label}. Ajustamos seu carrinho."

    return f"Para {label}, o limite é de {settings.ORDER_MAX_UNITS_PER_ITEM} pares por pedido."
