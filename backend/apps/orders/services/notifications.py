import logging
from uuid import UUID

from django.conf import settings
from django.core.mail import send_mail
from django.urls import reverse

from apps.orders.models import Order
from apps.orders.services.whatsapp import describe_order

logger = logging.getLogger(__name__)


def notify_new_order(order_id: UUID) -> None:
    _notify_owner(order_id, "Novo pedido")


def notify_payment_approved(order_id: UUID) -> None:
    _notify_owner(order_id, "Pagamento aprovado")


def _notify_owner(order_id: UUID, title: str) -> None:
    if not settings.ORDER_NOTIFICATION_EMAIL:
        return

    try:
        order = Order.objects.select_related("meeting_point").get(id=order_id)
        send_mail(
            subject=f"{title}: {order.code}",
            message=_message(order),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[settings.ORDER_NOTIFICATION_EMAIL],
        )
    except Exception:
        logger.exception("order_notification_failed order=%s", order_id)


def _message(order: Order) -> str:
    panel_url = settings.SITE_URL + reverse("panel:order_detail", args=[order.id])
    # Em uma linha só, a observação não consegue imitar o link do painel ou o aviso de pagamento.
    note = " ".join(order.customer_note.split())
    return f"{describe_order(order, note)}\nWhatsApp: +{order.customer_phone}\n\nVer no painel: {panel_url}\n"
