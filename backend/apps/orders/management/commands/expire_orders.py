from typing import Any

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.orders.services.lifecycle import expire_overdue


class Command(BaseCommand):
    help = "Expira pedidos com a reserva vencida e devolve as meias ao estoque."

    def handle(self, *args: Any, **options: Any) -> None:
        expired = expire_overdue(timezone.now())
        self.stdout.write(f"Pedidos expirados: {expired}")
