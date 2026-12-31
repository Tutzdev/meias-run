# Architecture

A modular Django monolith. One process, one database, no queue: the store sells in one city and runs on a 1 vCPU VPS shared with other systems.

```
backend/
  config/         settings, environment helpers, root urls, wsgi
  apps/           one package per area of the shop, each with its own urls, views, models and services
    store/        shop settings, meeting points, legal pages
    catalog/      categories, products, colorways, variants (stock lives here)
    cart/         session cart, no database table
    orders/       checkout, order lifecycle, stock reservation, WhatsApp hand-off
    payments/     Mercado Pago gateway, webhook, payment records
    panel/        the owner's screens: orders, products, stock, shop settings
  tests/          the same folders as apps/, plus security/ and support/
  requirements/   base.txt runs the site, dev.txt adds the tools
frontend/
  templates/      HTML, one folder per app
  styles/         Tailwind source
  static/         scripts, fonts, brand and knitted sock layers
  tools/knit/     the script that draws the socks
deploy/           release scripts, systemd units, Nginx
docs/             architecture, operations, payments, decisions
manage.py         runs every Django command from the root
```

Every app is self-contained: `urls.py` declares its routes and `backend/config/urls.py` includes them under a prefix, which is what a Blueprint does in Flask.

Views only translate HTTP. Business rules live in `backend/apps/<app>/services/`. Dependencies point one way:

`panel -> payments -> orders -> cart -> catalog -> store`

The informative pages in `apps/store/views.py` sit at the edge and may read from any module; `apps/store/models.py` depends on nothing.

`orders` never imports `payments`: the checkout redirects to `payments:start`, and `payments` calls the order lifecycle.

## How a sale works

1. The customer fills a session cart and goes to checkout. No account is needed.
2. Placing the order takes the stock and creates the order in one transaction.
3. The customer either pays on Mercado Pago or chooses to arrange payment on WhatsApp.
4. The order page opens WhatsApp with the whole order written to the owner. The order is also in the panel, so a sale is never lost if the customer does not send the message.
5. Owner and customer agree on where and when. There is no shipping of any kind.

## Contracts between modules

```python
# backend/apps/cart/services/cart.py
@dataclass(frozen=True)
class CartLine:
    variant: Variant  # select_related colorway__product
    quantity: int
    unit_price: Decimal
    subtotal: Decimal


class Cart:
    def __init__(self, session: SessionBase) -> None: ...
    def add(self, variant_id: int, quantity: int = 1) -> None: ...
    def set_quantity(self, variant_id: int, quantity: int) -> None: ...  # 0 removes
    def remove(self, variant_id: int) -> None: ...
    def clear(self) -> None: ...
    def lines(self) -> list[CartLine]: ...  # drops variants that no longer exist or are hidden
    @property
    def total(self) -> Decimal: ...
    @property
    def count(self) -> int: ...


# backend/apps/orders/services/placement.py
@dataclass(frozen=True)
class CheckoutData:
    checkout_key: UUID
    customer_name: str
    customer_phone: str  # normalised, 55 + area code + number
    fulfillment: str
    payment_method: str
    meeting_point: MeetingPoint | None
    location_note: str
    customer_note: str


class OutOfStock(Exception): ...  # .lines tells which items and how many are left


class EmptyCart(Exception): ...


class TooManyOpenOrders(Exception): ...


def place_order(data: CheckoutData, lines: Sequence[CartLine], now: datetime) -> Order: ...


# backend/apps/orders/services/lifecycle.py
class InvalidTransition(Exception): ...


def mark_paid(order_id: UUID, now: datetime) -> Order: ...  # idempotent
def mark_delivered(order_id: UUID, now: datetime) -> Order: ...
def cancel(order_id: UUID, now: datetime) -> Order: ...  # returns stock once
def flag_attention(order_id: UUID, reason: str) -> None: ...
def expire_overdue(now: datetime) -> int: ...  # returns stock once


# backend/apps/orders/services/whatsapp.py
def owner_link(order: Order) -> str: ...  # customer -> owner, whole order in the text
def customer_link(order: Order) -> str: ...  # owner -> customer, used in the panel
def contact_link() -> str: ...  # plain "hello" to the owner


# backend/apps/payments/services/checkout.py
def online_payment_enabled() -> bool: ...
def start_checkout(order: Order) -> str: ...  # provider URL, reused for the same order
```

## URL names

`catalog:home` `/`, `catalog:list` `/meias/` (`?categoria=slug&tamanho=39-43`), `catalog:product` `/meias/<slug>/` (`?cor=<id>`)
`store:how_it_works` `/como-funciona/`, `store:terms` `/termos/`, `store:privacy` `/privacidade/`, `store:robots`, `store:sitemap`, `store:health` `/saude/`
`cart:detail` `/carrinho/`, `cart:add`, `cart:update`, `cart:remove` (POST: `variant`, `quantity`)
`orders:checkout` `/pedido/finalizar/`, `orders:detail` `/pedido/<uuid>/`
`payments:start` `/pagamento/<uuid>/iniciar/` (POST), `payments:return` `/pagamento/<uuid>/retorno/`, `payments:webhook` `/pagamento/webhook/`
`panel:login`, `panel:logout`, `panel:orders`, `panel:order_detail`, `panel:products`, `panel:product_create`, `panel:product_edit`, `panel:settings`

## Rules that must always hold

- Stock never goes below zero and is never sold twice. Stock is taken with `UPDATE ... WHERE stock >= quantity`, in variant id order.
- Stock returns exactly once when an order is cancelled or expires.
- Submitting the same checkout twice gives the same order (`checkout_key`).
- Prices come from the database, never from the browser.
- A webhook is only a hint. The payment is read again from Mercado Pago, and amount, currency and order are checked.
- A payment that arrives after the order expired takes the stock again if it can. If it cannot, the order is paid and flagged for the owner.
- While `StoreSettings.accepting_orders` is off, anyone can browse, only signed-in staff can place orders, and the site is `noindex`.
- No shipping. Copy never mentions freight, mail or delivery times.
