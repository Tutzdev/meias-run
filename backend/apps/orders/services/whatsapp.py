from urllib.parse import quote

from django.conf import settings
from django.template.defaultfilters import floatformat

from apps.catalog.models import Variant
from apps.orders.models import Order, OrderItem
from apps.store.models import StoreSettings

GREETING = "Oi! Vim pelo site da Meias Run."
MAX_LISTED_ITEMS = 20
SIZE_LABELS = dict(Variant.Size.choices)


def owner_link(order: Order) -> str:
    order_url = settings.SITE_URL + order.get_absolute_url()
    details = describe_order(order, order.customer_note)
    text = f"Oi! Fiz um pedido no site da Meias Run.\n\n{details}\n\nAcompanhar o pedido: {order_url}"

    return _link(StoreSettings.load().whatsapp_number, text)


def customer_link(order: Order) -> str:
    first_name = order.customer_name.partition(" ")[0]
    text = f"Oi, {first_name}! Aqui é da Meias Run. Vamos combinar a entrega do seu pedido {order.code}?"

    return _link(order.customer_phone, text)


def contact_link() -> str:
    return _link(StoreSettings.load().whatsapp_number, GREETING)


def size_label(size: str) -> str:
    return SIZE_LABELS.get(size, size)


def describe_order(order: Order, note: str) -> str:
    sections = [
        f"*Pedido {order.code}*",
        *_describe_items(list(order.items.all())),
        f"*Total: {_money(order.total)}*",
        "",
        f"Nome: {order.customer_name}",
        f"Recebimento: {_describe_fulfillment(order)}",
        _describe_payment(order),
    ]

    if note:
        sections.append(f"Observação: {note}")

    return "\n".join(sections)


def _describe_items(items: list[OrderItem]) -> list[str]:
    listed = [_describe_item(item) for item in items[:MAX_LISTED_ITEMS]]
    hidden = len(items) - len(listed)

    if hidden:
        listed.append(f"E mais {hidden} no link do pedido.")

    return listed


def _describe_item(item: OrderItem) -> str:
    details = f"{item.product_name}, {item.color_name}, {size_label(item.size)}"
    return f"{item.quantity}x {details}: {_money(item.subtotal)}"


def _describe_fulfillment(order: Order) -> str:
    if order.fulfillment == Order.Fulfillment.PICKUP:
        return "vou buscar com o vendedor"

    place = ", ".join(str(part) for part in (order.meeting_point, order.location_note) if part)
    return f"entrega em local combinado ({place})" if place else "entrega em local combinado"


def _describe_payment(order: Order) -> str:
    is_online = order.payment_method == Order.PaymentMethod.ONLINE

    if order.paid_at and is_online:
        return "Pagamento confirmado pelo site. Confira no painel."

    if order.paid_at:
        return "Pagamento: já feito ao vendedor"

    return "Pagamento: pelo site, ainda não confirmado" if is_online else "Pagamento: a combinar"


def _money(value: object) -> str:
    return f"R$ {floatformat(value, '2g')}"


def _link(phone: str, text: str) -> str:
    return f"https://wa.me/{phone}?text={quote(text)}"
