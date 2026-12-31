import logging
from argparse import ArgumentParser
from datetime import timedelta
from typing import Any

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.orders.models import Order
from apps.payments.models import Checkout
from apps.payments.services.confirmation import sync_checkout
from apps.payments.services.gateway import GatewayError
from apps.payments.services.provider import provider_configured

logger = logging.getLogger(__name__)

DEFAULT_HOURS = 24
UNPAID_STATUSES = (Order.Status.AWAITING_PAYMENT, Order.Status.EXPIRED, Order.Status.CANCELLED)


class Command(BaseCommand):
    help = "Reads recent unpaid online orders again at the payment provider, in case a webhook was lost."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--hours", type=int, default=DEFAULT_HOURS)

    def handle(self, *args: Any, **options: Any) -> None:
        if not provider_configured():
            self.stdout.write("Online payment is not configured.")
            return

        now = timezone.now()
        since = now - timedelta(hours=options["hours"])
        checkouts = Checkout.objects.filter(
            created_at__gte=since,
            order__status__in=UNPAID_STATUSES,
            order__paid_at=None,
        ).order_by("id")
        checked = failed = 0

        for checkout in checkouts:
            try:
                sync_checkout(checkout, now)
                checked += 1
            except GatewayError as error:
                failed += 1
                logger.warning("payment_reconcile_failed order=%s error=%s", checkout.order_id, type(error).__name__)

        self.stdout.write(f"Checked {checked}, failed {failed}.")
