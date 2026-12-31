from django.http import HttpRequest

from apps.cart.services.cart import Cart


def cart(request: HttpRequest) -> dict[str, Cart]:
    return {"cart": Cart(request.session)}
