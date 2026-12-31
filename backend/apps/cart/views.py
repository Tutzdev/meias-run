from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from apps.cart import notices
from apps.cart.forms import AddToCartForm, RemoveFromCartForm, UpdateCartForm
from apps.cart.services.cart import Cart
from apps.cart.services.limits import VariantUnavailable, add_to_cart, change_quantity, fit_to_stock

CART_CHANGED_EVENT = "carrinho-mudou"


@require_safe
@never_cache
def detail(request: HttpRequest) -> HttpResponse:
    cart = Cart(request.session)

    for change in fit_to_stock(cart):
        notices.notify_limited(request, change)

    return render(request, "cart/detail.html", {"cart": cart})


@require_POST
def add(request: HttpRequest) -> HttpResponse:
    form = AddToCartForm(request.POST)

    if form.is_valid():
        _add(request, form.cleaned_data["variant"], form.cleaned_data["quantity"])
    else:
        messages.error(request, notices.INVALID_CHOICE)

    return _respond(request, "cart/_added.html")


@require_POST
def update(request: HttpRequest) -> HttpResponse:
    form = UpdateCartForm(request.POST)

    if form.is_valid():
        _change_quantity(request, form.cleaned_data["variant"], form.cleaned_data["quantity"])
    else:
        messages.error(request, notices.INVALID_CHOICE)

    return _respond(request, "cart/_updated.html")


@require_POST
def remove(request: HttpRequest) -> HttpResponse:
    form = RemoveFromCartForm(request.POST)

    if form.is_valid():
        Cart(request.session).remove(form.cleaned_data["variant"])
    else:
        messages.error(request, notices.INVALID_CHOICE)

    return _respond(request, "cart/_updated.html")


def _add(request: HttpRequest, variant_id: int, quantity: int) -> None:
    try:
        change = add_to_cart(Cart(request.session), variant_id, quantity)
    except VariantUnavailable:
        messages.error(request, notices.UNAVAILABLE)
        return

    notices.notify_added(request, change)


def _change_quantity(request: HttpRequest, variant_id: int, quantity: int) -> None:
    try:
        change = change_quantity(Cart(request.session), variant_id, quantity)
    except VariantUnavailable:
        messages.error(request, notices.UNAVAILABLE)
        return

    if change.is_limited:
        notices.notify_limited(request, change)


def _respond(request: HttpRequest, partial: str) -> HttpResponse:
    if not request.htmx:
        return redirect("cart:detail")

    response = render(request, partial, {"cart": Cart(request.session)})
    response["HX-Trigger"] = CART_CHANGED_EVENT
    return response
