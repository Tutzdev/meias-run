from http import HTTPStatus
from uuid import UUID

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from apps.cart.notices import notify_limited
from apps.cart.services.cart import Cart
from apps.cart.services.limits import CartChange, fit_to_stock
from apps.orders.forms import CheckoutForm
from apps.orders.models import Order
from apps.orders.services import whatsapp
from apps.orders.services.lifecycle import holds_stock
from apps.orders.services.placement import (
    EmptyCart,
    OutOfStock,
    StoreClosed,
    TooManyOpenOrders,
    TotalChanged,
    place_order,
)
from apps.orders.services.stage import stage_of
from apps.store.models import StoreSettings

CLOSED = "A loja ainda não está aberta para pedidos."
STALE_PAGE = "Esta página ficou desatualizada. Confira seus dados e tente de novo."
TOTAL_CHANGED = "O total do pedido mudou. Confira o novo valor antes de confirmar."
TOO_MANY_ORDERS = "Este número já tem pedidos em aberto. Resolva um deles com o vendedor antes de fazer outro."


@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def checkout(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        return _submit_checkout(request)

    cart = Cart(request.session)

    for change in fit_to_stock(cart):
        notify_limited(request, change)

    if not cart.lines():
        return redirect("cart:detail")

    if not _can_order(request):
        messages.warning(request, CLOSED)
        return redirect("cart:detail")

    return _render_checkout(request, CheckoutForm(), cart)


@never_cache
@require_safe
def detail(request: HttpRequest, order_id: UUID) -> HttpResponse:
    order = get_object_or_404(
        Order.objects.select_related("meeting_point").prefetch_related("items"),
        id=order_id,
    )
    stage = stage_of(order, timezone.now())

    if request.htmx and request.GET.get("etapa") == stage:
        return _keep_private(HttpResponse(status=HTTPStatus.NO_CONTENT))

    context = {
        "order": order,
        "stage": stage,
        "holds_stock": holds_stock(order),
        "owner_link": whatsapp.owner_link(order),
        "contact_link": whatsapp.contact_link(),
    }
    template = "orders/_status.html" if request.htmx else "orders/detail.html"
    return _keep_private(render(request, template, context))


def _submit_checkout(request: HttpRequest) -> HttpResponse:
    cart = Cart(request.session)
    form = CheckoutForm(request.POST)

    if form.is_valid():
        return _place(request, form, cart)

    if form.was_tampered:
        messages.error(request, STALE_PAGE)
        return redirect("orders:checkout")

    return _render_checkout(request, form, cart)


def _place(request: HttpRequest, form: CheckoutForm, cart: Cart) -> HttpResponse:
    try:
        order = place_order(
            form.to_checkout_data(),
            cart.lines(),
            timezone.now(),
            allow_closed=request.user.is_staff,
            expected_total=form.cleaned_data["shown_total"],
        )
    except EmptyCart:
        return redirect("cart:detail")
    except StoreClosed:
        messages.warning(request, CLOSED)
        return redirect("cart:detail")
    except OutOfStock as error:
        return _show_shortage(request, form, cart, error)
    except TotalChanged:
        form.add_error(None, TOTAL_CHANGED)
        return _render_checkout(request, form, cart)
    except TooManyOpenOrders:
        form.add_error(None, TOO_MANY_ORDERS)
        return _render_checkout(request, form, cart)

    cart.clear()
    return redirect(order)


def _show_shortage(request: HttpRequest, form: CheckoutForm, cart: Cart, error: OutOfStock) -> HttpResponse:
    for line in error.lines:
        cart.set_quantity(line.variant.id, line.left)
        notify_limited(request, CartChange(line.variant, line.wanted, line.left))

    return _render_checkout(request, form, cart)


def _render_checkout(request: HttpRequest, form: CheckoutForm, cart: Cart) -> HttpResponse:
    if not cart.lines():
        return redirect("cart:detail")

    context = {"form": form, "cart": cart, "shown_total": str(cart.total)}
    return render(request, "orders/checkout.html", context)


def _can_order(request: HttpRequest) -> bool:
    return request.user.is_staff or StoreSettings.load().accepting_orders


def _keep_private(response: HttpResponse) -> HttpResponse:
    # Com no-referrer o navegador manda "Origin: null" e o CSRF recusa o POST que inicia o pagamento.
    response["Referrer-Policy"] = "same-origin"
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response
