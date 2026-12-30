from uuid import uuid4

from cart.services.cart import CartLine
from orders.models import Order
from orders.services.placement import CheckoutData


def checkout_data(**overrides):
    values = {
        "checkout_key": uuid4(),
        "customer_name": "Ana Souza",
        "customer_phone": "5524988887777",
        "fulfillment": Order.Fulfillment.MEETUP,
        "payment_method": Order.PaymentMethod.ARRANGED,
        "meeting_point": None,
        "location_note": "Vila Santa Cecília",
        "customer_note": "",
    }
    return CheckoutData(**(values | overrides))


def cart_line(variant, quantity=1):
    return CartLine(variant, quantity, variant.colorway.product.price)


def stock_of(variant):
    return type(variant).objects.get(id=variant.id).stock
