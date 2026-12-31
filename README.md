<p align="center">
  <img src="frontend/static/brand/og.png" width="100%" alt="Meias Run: a pair of blue knitted socks running next to the words Corre que tem meia">
</p>

# Meias Run

Online store built for a real client who sells socks in person in Volta Redonda, Brazil. Customers buy without an account, the stock is held while they pay, and the whole order lands in the owner's WhatsApp, where the two agree on a place to meet. There is no shipping.

[![CI](https://github.com/Tutzdev/meias-run/actions/workflows/ci.yml/badge.svg)](https://github.com/Tutzdev/meias-run/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-1d5cff?style=flat-square&logo=python&logoColor=white)
![Django 5.2](https://img.shields.io/badge/Django-5.2_LTS-1d5cff?style=flat-square&logo=django&logoColor=white)
![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-1d5cff?style=flat-square&logo=postgresql&logoColor=white)
![HTMX](https://img.shields.io/badge/HTMX-2-1d5cff?style=flat-square&logo=htmx&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-4-1d5cff?style=flat-square&logo=tailwindcss&logoColor=white)
![pytest](https://img.shields.io/badge/pytest-625_tests-1d5cff?style=flat-square&logo=pytest&logoColor=white)

**Live:** https://meiasrun.187-127-28-99.sslip.io (sample products until the owner opens the shop)

![Home page on desktop](docs/images/home-desktop.webp)

## The problem

Selling through chat works until two people want the last pair. A regular shop template does not fit either, because it assumes freight, an address and a carrier. What this shop needed:

- Two customers must never buy the same last pair, even in the same second.
- A pair must not stay locked forever because someone gave up halfway.
- A double click, or a page sent twice on a bad mobile connection, must not create two orders.
- "The payment was approved" must come from the payment provider, not from whoever calls the webhook.
- A sale must reach the owner even if the customer never presses send on WhatsApp.
- The owner is not technical and runs everything from his phone.
- It runs on a 1 vCPU server next to other systems in production.

## Backend highlights

- **Stock is never sold twice.** Placing an order runs `UPDATE ... SET stock = stock - n WHERE stock >= n` for every item in one transaction, always in variant id order so that two carts cannot deadlock. Tests with real threads on PostgreSQL send 12 buyers after the last pair and expect exactly one order.
- **Stock returns exactly once.** Cancelling, expiring and a late payment all lock the order row and go through one explicit table of allowed transitions.
- **Idempotent checkout.** Each checkout page carries a key. The same key always gives the same order, under a race too.
- **The price the customer saw is the price charged.** Prices come from the database. If one changed while the page was open, the customer confirms the new total.
- **A webhook is only a hint.** The signature is verified, then the payment is read again from Mercado Pago. Amount, currency, order and environment must match before the order is marked as paid.
- **Lost webhooks are recovered.** A job reads unpaid orders from the provider every five minutes, and always runs before the one that expires them.
- **Late payments are handled, not ignored.** If the money arrives after the hold ended, the order takes the stock again. If the pair is gone, the order is flagged for the owner.
- **Stock edits do not erase sales.** The panel saves the difference between what the owner saw and what he typed, so a sale made meanwhile still counts.
- **Safe photo uploads.** Files are decoded, size checked, stripped of metadata and encoded again as WebP under a random name.
- **Small attack surface.** Strict Content Security Policy without inline scripts or styles, login lockout, rate limits in Nginx, a locked-down systemd unit and no public Django admin.
- **Personal data kept to a minimum.** No tracking and no customer accounts. The owner can erase a customer's data from a finished order.

## How a sale works

```mermaid
sequenceDiagram
    actor C as Customer
    participant S as Meias Run
    participant M as Mercado Pago
    actor O as Owner

    C->>S: Checkout (name, WhatsApp, place)
    S->>S: One transaction: take stock, create order
    alt Pay now with Pix or card
        C->>M: Hosted payment page
        M-->>S: Webhook (a hint)
        S->>M: Read the payment again
        S->>S: Mark as paid
    else Arrange payment
        S->>S: Hold the socks for 48 h
    end
    C->>O: Order written in WhatsApp, one tap to send
    S-->>O: Same order in the panel
    C->>O: Agree on place and time
    O->>S: Mark as delivered
```

## Order states

```mermaid
stateDiagram-v2
    [*] --> AwaitingPayment: pay on the site
    [*] --> Placed: arrange payment
    AwaitingPayment --> Paid
    AwaitingPayment --> Expired: 30 min
    Placed --> Paid
    Placed --> Delivered
    Placed --> Expired: 48 h without an agreement
    Paid --> Delivered
    AwaitingPayment --> Cancelled
    Placed --> Cancelled
    Paid --> Cancelled
    Expired --> Paid: late payment
    Cancelled --> Paid: late payment, flagged
    Delivered --> [*]
```

## Architecture

A modular monolith. One process and one database, with no queue, because that is what a shop in one city needs.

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

Each app owns its routes and `backend/config/urls.py` only includes them, the same idea as a Flask Blueprint. Views translate HTTP and nothing else. Rules live in `services/`, and dependencies point one way: `panel → payments → orders → cart → catalog → store`. More in [docs/architecture.md](docs/architecture.md).

| Decision | Why |
| --- | --- |
| [Stock is taken when the order is placed](docs/adr/0001-stock-reservation.md) | Taking it at payment time would sell the same pair twice |
| [The customer sends the WhatsApp message](docs/adr/0002-whatsapp-handoff.md) | No API account needed, and the panel keeps the true order |
| [Payments are confirmed at the provider](docs/adr/0003-payment-confirmation.md) | A forged or repeated webhook changes nothing |

## Design

The M of the logo is a pair of socks running. The palette is blue, and the product colours do the rest. Socks without a photo are not stock images: a Python script knits them stitch by stitch into layers, and the page colours those layers with the colours, pattern and height the owner chose. See [docs/brand.md](docs/brand.md).

| Product | Checkout | Order | Owner panel |
| --- | --- | --- | --- |
| ![Product page](docs/images/product.webp) | ![Checkout on a phone](docs/images/checkout-mobile.webp) | ![Order on a phone](docs/images/order-mobile.webp) | ![Orders in the owner's panel](docs/images/panel-orders-mobile.webp) |

## Run it

With Docker:

```bash
docker compose up
```

Open http://localhost:8085. Sample products are created on the first run. To use the panel at `/painel/`:

```bash
docker compose run --rm web python manage.py create_owner dono
```

Without Docker you need Python 3.12, Node 20 and PostgreSQL:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements/dev.txt
npm --prefix frontend ci && npm --prefix frontend run css
export DJANGO_DEBUG=true DATABASE_URL=postgres://postgres@localhost:5432/meiasrun
python manage.py migrate
python manage.py seed_demo
python manage.py runserver 8085
```

## Tests

```bash
pytest
```

625 tests against a real PostgreSQL, including the races: last pair, double submit, cancel against expire, payment against expire, stock edit against sale, and repeated webhooks.

## Operations

Releases are published by hand from GitHub Actions, numbered, and can be rolled back. A release that fails its health check goes back by itself. Installation, backups, domain change and logs are in [docs/operations.md](docs/operations.md), and turning payments on is in [docs/payments.md](docs/payments.md).

---

Built by [Tutz.dev](https://github.com/Tutzdev).
