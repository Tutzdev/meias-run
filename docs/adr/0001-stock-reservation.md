# 1. Stock is reserved when the order is placed

## Context

The store sells a few pairs of each size, to people who often buy at the same moment because the owner has just posted a link. Overselling means telling someone who already paid that the socks are gone. Payment can take minutes (Pix) or be arranged in a conversation that lasts days. There is one PostgreSQL database and no queue.

## Decision

Stock is a counter on `Variant`. Placing an order takes the stock and creates the order in the same transaction, with a deadline in `reserved_until`: short for online payment, long for payment arranged on WhatsApp.

- **Taking stock** is `UPDATE ... SET stock = stock - n WHERE id = ? AND stock >= n`. PostgreSQL checks the condition again after waiting for the row lock, so no earlier read has to be trusted. The condition must stay on the variant row itself: a subquery would be answered from the old snapshot.
- **Rows are always updated in variant id order**, so two carts with the same items in opposite order wait for each other instead of deadlocking.
- **Idempotency** comes from `checkout_key`, a unique UUID created with the form. The order row is inserted before the stock is taken, so a second submission waits, fails on the unique constraint and receives the first order.
- **The limit of unpaid orders per phone** is a count, which no constraint can protect. An advisory transaction lock on the phone number makes the count and the insert one step.
- **Every status change locks the order row** and checks the `TRANSITIONS` table. Stock goes back in the same transaction that moves the order to cancelled or expired, so it goes back once.
- **Expiry** is a command run by a timer. Each order is its own transaction and is checked again after the lock. If the timer stops, orders keep their stock and a late payment is still correct; the page and the payment start both compare the deadline with the clock.
- **An agreed handover does not expire.** When the owner confirms the arrangement, `reserved_until` is cleared and the pairs stay with that order until it is delivered or cancelled.
- **A payment after expiry** takes all the items again or none. Without stock the order is still marked as paid, because the money is real, and it is flagged for the owner.
- **The total shown to the customer** travels with the form and is only compared, never used. If a price changed meanwhile, the customer confirms again.

## Consequences

- An unpaid order holds stock until its deadline. One order is capped at `ORDER_MAX_UNITS` pairs, a phone has a limit of unpaid orders and Nginx limits checkout requests. Someone with many addresses and invented numbers can still hold stock until the owner cancels.
- If the expiry timer stops, stock stays held longer than promised. Nothing is oversold.
- A paid order that never got its stock back keeps `reserved_until`, and cancelling it returns nothing. A dedicated boolean column would say this more clearly.
- These rules are tested with real threads against PostgreSQL. SQLite can not run them.
