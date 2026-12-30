from urllib.parse import quote

from orders.models import Order
from store.models import StoreSettings

GREETING = "Oi! Vim pelo site da Meias Run."


def owner_link(order: Order) -> str:
    raise NotImplementedError


def customer_link(order: Order) -> str:
    raise NotImplementedError


def contact_link() -> str:
    return _link(StoreSettings.load().whatsapp_number, GREETING)


def _link(phone: str, text: str) -> str:
    return f"https://wa.me/{phone}?text={quote(text)}"
