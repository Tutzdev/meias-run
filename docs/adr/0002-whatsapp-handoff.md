# 2. The order is handed to the owner through a WhatsApp link

## Context

There is no shipping. Owner and customer always have to talk to agree on a place and a time, and the owner already does this on WhatsApp. The official WhatsApp API needs a business account, approved templates and a cost per message.

## Decision

After the order is saved, its page shows a `wa.me` link with the whole order written as text. The customer sends the message, which also opens the conversation both sides need.

- The order is saved before the link exists. A customer who never sends the message still has an order in the panel, and the owner can get an e-mail.
- The browser may try to open WhatsApp by itself once, right after the order or the payment. Pop-up blockers can stop it, so the button is always on the page.
- **The panel is the truth, not the message.** The customer can edit the text before sending it, including the total and "Pagamento confirmado pelo site". The message carries the order code and a link, and tells the owner to check the panel.
- The order page is public behind a random UUID, because there are no accounts. It is not cached and not indexed, and it uses `Referrer-Policy: same-origin`, so the address does not leak to other sites. `no-referrer` would make browsers send `Origin: null` and Django would refuse the form that starts the payment.
- E-mails are sent after the commit. A failure is logged and never undoes a sale.

## Consequences

- No API cost and no account approval, but the site can not know whether the message was sent.
- Whoever has the link sees the order. The page shows the items, the place and the note, not the phone number.
- Very long orders are shortened in the message, because the link has a practical size limit. The rest is on the order page.
- E-mail is sent inside the request, so a slow mail server delays the answer by up to `EMAIL_TIMEOUT`.
