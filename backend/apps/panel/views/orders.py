from collections.abc import Callable
from datetime import datetime
from functools import partial
from uuid import UUID

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.orders.models import Order
from apps.orders.services import lifecycle, whatsapp
from apps.panel.access import staff_required
from apps.panel.services.orders import Tab, count_by_tab, orders_in, resolve_attention, search_orders, timeline

ORDERS_PER_PAGE = 20
SEARCH_MAX_LENGTH = 60
NULL_CHARACTER = "\x00"
STALE_ORDER = "Não deu para fazer isso, porque a situação do pedido mudou. Confira abaixo como ele está agora."


@staff_required
@require_GET
def order_list(request: HttpRequest) -> HttpResponse:
    search = request.GET.get("busca", "").replace(NULL_CHARACTER, "").strip()[:SEARCH_MAX_LENGTH]
    selected = request.GET.get("situacao")
    tab = Tab(selected) if selected in Tab.values else Tab.TO_RESOLVE
    orders = search_orders(search) if search else orders_in(tab)
    counts = count_by_tab()

    context = {
        "page": Paginator(orders, ORDERS_PER_PAGE).get_page(request.GET.get("pagina")),
        "search": search,
        "selected_tab": None if search else tab,
        "tabs": [(option, counts[option]) for option in Tab],
    }
    return render(request, "panel/orders.html", context)


@staff_required
@require_GET
def order_detail(request: HttpRequest, order_id: UUID) -> HttpResponse:
    order = get_object_or_404(
        Order.objects.select_related("meeting_point").prefetch_related("items", "payments"),
        id=order_id,
    )
    is_arranged = order.payment_method == Order.PaymentMethod.ARRANGED
    has_customer = bool(order.customer_phone)
    can_become = partial(lifecycle.can_transition, order)
    context = {
        "order": order,
        "events": timeline(order),
        "customer_link": whatsapp.customer_link(order) if has_customer else "",
        "can_mark_paid": is_arranged and has_customer and can_become(Order.Status.PAID),
        "can_mark_delivered": can_become(Order.Status.DELIVERED),
        "can_cancel": can_become(Order.Status.CANCELLED),
        "can_confirm": order.status == Order.Status.PLACED and order.reserved_until is not None,
        "can_anonymize": order.status in lifecycle.FINISHED_STATUSES and has_customer,
    }
    return render(request, "panel/order_detail.html", context)


@staff_required
@require_POST
def order_confirm(request: HttpRequest, order_id: UUID) -> HttpResponse:
    return _transition(
        request,
        order_id,
        lifecycle.confirm_arrangement,
        "Combinado. As meias ficam separadas até você entregar ou cancelar.",
    )


@staff_required
@require_POST
def order_anonymize(request: HttpRequest, order_id: UUID) -> HttpResponse:
    return _transition(request, order_id, lifecycle.anonymize, "Dados do cliente apagados.")


@staff_required
@require_POST
def order_paid(request: HttpRequest, order_id: UUID) -> HttpResponse:
    get_object_or_404(Order, id=order_id, payment_method=Order.PaymentMethod.ARRANGED)
    return _transition(request, order_id, lifecycle.mark_paid, "Pagamento anotado.")


@staff_required
@require_POST
def order_delivered(request: HttpRequest, order_id: UUID) -> HttpResponse:
    return _transition(request, order_id, lifecycle.mark_delivered, "Pedido entregue.")


@staff_required
@require_POST
def order_cancel(request: HttpRequest, order_id: UUID) -> HttpResponse:
    return _transition(request, order_id, lifecycle.cancel, "Pedido cancelado.")


@staff_required
@require_POST
def order_resolve(request: HttpRequest, order_id: UUID) -> HttpResponse:
    get_object_or_404(Order, id=order_id)
    resolve_attention(order_id)
    messages.success(request, "Marcado como resolvido.")
    return redirect("panel:order_detail", order_id)


def _transition(
    request: HttpRequest,
    order_id: UUID,
    change: Callable[[UUID, datetime], Order],
    success: str,
) -> HttpResponse:
    get_object_or_404(Order, id=order_id)

    try:
        change(order_id, timezone.now())
        messages.success(request, success)
    except lifecycle.InvalidTransition:
        messages.error(request, STALE_ORDER)

    return redirect("panel:order_detail", order_id)
