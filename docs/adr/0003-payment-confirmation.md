# 0003. Online payment through Mercado Pago's Orders API, confirmed by reading it back

Status: accepted, 2026-12-30

## Context

Customers may pay with Pix or card on Mercado Pago's own page. The store never sees card data. Three things can go wrong: a forged or repeated notification marks an order as paid, a notification never arrives, or money arrives after the stock hold ended.

Mercado Pago has two APIs behind the hosted page (Checkout Pro). What its documentation said on 2026-12-30:

- The reference calls the Orders API "Recommended" and the Preferences API "Legacy". Preferences keeps working, but new integrations are told to use Orders. No shutdown date was found. ([overview](https://www.mercadopago.com.br/developers/en/reference/online-payments/checkout-pro-orders/overview))
- `POST /v1/orders` with `type: online` and `processing_mode: manual` returns `checkout_url`. `payer.email` is required. ([create order](https://www.mercadopago.com.br/developers/en/reference/online-payments/checkout-pro/create-order/post))
- `GET /v1/orders/{id}` returns status, amounts, currency, `external_reference` and each payment. It has no `live_mode` field. ([get order](https://www.mercadopago.com.br/developers/en/reference/online-payments/checkout-pro/get-order/get))
- Orders has no `notification_url` in the request. The webhook address is set only in the developer panel. ([migration guide](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/resources/migrate-payments-to-orders))
- `x-signature` is an HMAC-SHA256 of `id:<data.id>;request-id:<x-request-id>;ts:<ts>;`, leaving out absent values. The answer must arrive within 22 seconds, otherwise the notification is sent again. ([notifications](https://www.mercadopago.com.br/developers/en/docs/checkout-pro-orders/notifications))

## Decision

**Orders API behind a small interface.** `PaymentGateway` has two methods, `create_checkout` and `fetch_order`. Only `mercadopago.py` knows the provider's field names, so replacing it touches one module and `provider.py`.

**A notification is only a hint.** The webhook body is ignored. The order id comes from the signed query string, must match `ORD[0-9A-Z]+`, and is read again from Mercado Pago. The return page and `reconcile_payments` use the same code. An order becomes paid only when the payment is `processed` and `accredited`, the currency is BRL, the environment matches, and the order total, the payment amount and the paid amount are all equal to our total. Anything else is flagged for the owner and never accepted.

**One transaction, one lock.** The order row is locked, the payment is stored under its unique provider id and `lifecycle.mark_paid` runs in the same transaction. Payment status only moves forward (pending, rejected, approved, refunded), so an old reading cannot undo a newer one.

**No lock during HTTP.** Two simultaneous clicks may create two provider orders. The unique row in `Checkout` picks one and both clicks get that URL. The other URL is never shown to anyone.

**An existing checkout is read before it is reused.** If it was already paid, the order is confirmed instead of charged again. If Mercado Pago closed it after a refusal, a new one replaces it.

## Consequences

- The customer types an e-mail on a short page before paying, because the API requires it. It goes to Mercado Pago and is not stored. Phone and name are not sent.
- The owner must register the webhook address by hand. See [payments.md](../payments.md).
- Order validity ends with the stock hold, rounded down to the minute. Pix may last up to 30 minutes from the checkout because the [Pix guide](https://www.mercadopago.com.br/developers/en/docs/checkout-api-orders/payment-integration/websites/pix) documents 30 minutes as its minimum. A Pix paid after the hold follows the late payment rule: take the stock again, or flag the order.
- A partial refund is stored as refunded, because the owner has to look at it either way.

## Not confirmed without credentials

- Test orders are recognised by the `ORDTST` prefix. It appears in the documentation's examples but is not stated as a rule. If it is wrong, opening the payment page fails and nobody is charged.
- The documentation says to lowercase the id before signing, while the official Python SDK signs it as received. Both forms are accepted. Each needs the secret.
- The Pix guide is for another checkout. That `default_payment_due_date` also limits Pix on the hosted page has to be checked in the first test purchase.
