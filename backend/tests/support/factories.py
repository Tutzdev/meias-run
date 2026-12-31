from decimal import Decimal
from itertools import count
from uuid import uuid4

from django.utils import timezone

from apps.catalog.models import Category, Colorway, Product, Variant
from apps.orders.models import Order, OrderItem
from apps.store.models import StoreSettings

_sequence = count(1)


def open_store(**overrides):
    store = StoreSettings.load()
    store.accepting_orders = True

    for field, value in overrides.items():
        setattr(store, field, value)

    store.save()
    return store


def make_product(**overrides):
    number = next(_sequence)
    category = (
        overrides.pop("category", None) or Category.objects.get_or_create(name="Esportivas", slug="esportivas")[0]
    )
    values = {"name": f"Meia {number}", "slug": f"meia-{number}", "price": Decimal("19.90"), "category": category}
    return Product.objects.create(**(values | overrides))


def make_variant(stock=5, size=Variant.Size.MEDIUM, product=None, **colorway_overrides):
    values = {"name": f"Azul {next(_sequence)}", "base_color": "#1F3FD6", "accent_color": "#FFC83D"}
    colorway = Colorway.objects.create(product=product or make_product(), **(values | colorway_overrides))
    return Variant.objects.create(colorway=colorway, size=size, stock=stock)


def make_order(variant=None, quantity=1, **overrides):
    variant = variant or make_variant()
    product = variant.colorway.product
    values = {
        "checkout_key": uuid4(),
        "status": Order.Status.PLACED,
        "fulfillment": Order.Fulfillment.MEETUP,
        "payment_method": Order.PaymentMethod.ARRANGED,
        "customer_name": "Ana Souza",
        "customer_phone": "5524988887777",
        "total": product.price * quantity,
        "terms_version": "1",
        "terms_accepted_at": timezone.now(),
    }
    order = Order.objects.create(**(values | overrides))
    OrderItem.objects.create(
        order=order,
        variant=variant,
        product_name=product.name,
        color_name=variant.colorway.name,
        size=variant.size,
        unit_price=product.price,
        quantity=quantity,
    )
    return order
