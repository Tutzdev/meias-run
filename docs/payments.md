# Turning online payment on

Online payment is off until a Mercado Pago token is configured. While it is off, customers arrange payment on WhatsApp.

## 1. Create the application

In [Suas integrações](https://www.mercadopago.com.br/developers/panel/app), with the shop owner's account, create an application for **Checkout Pro** using the **Orders API**.

## 2. Test first

1. In the **Test** environment, copy the Access Token.
2. Open **Webhooks**, choose **Test**, enter `https://<site>/pagamento/webhook/` and select the event **Order (Mercado Pago)**. Also select **Chargebacks**.
3. Save and copy the secret signature.
4. Set on the server, then restart the app:

```
MERCADOPAGO_ENABLED=true
MERCADOPAGO_LIVE_MODE=false
MERCADOPAGO_ACCESS_TOKEN=<test token>
MERCADOPAGO_WEBHOOK_SECRET=<test secret>
```

5. Buy something with a [test card](https://www.mercadopago.com.br/developers/en/docs/checkout-pro-orders/integration-test/test-purchase-with-card), in a private window. Cardholder `APRO` approves, `OTHE` refuses. If the e-mail is refused, use one ending in `@testuser.com`.
6. Check that the order became paid, that the webhook got status 200 in the Mercado Pago panel, that boleto is not offered and that an unpaid Pix expires.

Test orders use real stock. Cancel them in the panel afterwards.

## 3. Go live

Activate the **Production** environment, register the same webhook address and events there, and replace both secrets:

```
MERCADOPAGO_LIVE_MODE=true
MERCADOPAGO_ACCESS_TOKEN=<production token>
MERCADOPAGO_WEBHOOK_SECRET=<production secret>
```

Make one small real purchase and refund it in Mercado Pago. The order must become paid and then ask for attention.

In live mode the webhook answers 503 while the secret is missing, and the payment page does not open if the token belongs to the other environment.

## 4. Lost notifications

Run this every five minutes with a systemd timer, before expiring overdue orders:

```
python manage.py reconcile_payments
```

It reads unpaid online orders from the last 24 hours (`--hours` changes that) and confirms the ones that were paid.

## Turning it off

Set `MERCADOPAGO_ENABLED=false` and keep the token. New payments stop, and payments already started are still confirmed.

## Logs

| Message | Meaning |
| --- | --- |
| `payment_confirmed` | Order paid |
| `payment_needs_attention` | Refund, chargeback, double payment or wrong amount. The reason is on the order in the panel |
| `payment_environment_mismatch` | The token does not match `MERCADOPAGO_LIVE_MODE` |
| `payment_webhook_bad_signature` | Wrong secret, or someone forging notifications |
| `payment_gateway_error` | Mercado Pago refused a request. The line has the status and error codes |

Refunds are made in the Mercado Pago app. The order is then flagged in the panel, and the owner decides whether to cancel it.
