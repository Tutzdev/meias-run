from django.db import models

from apps.orders.models import Order


class Checkout(models.Model):
    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name="checkout")
    provider_reference = models.CharField(max_length=80, unique=True)
    redirect_url = models.URLField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.provider_reference


class Payment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pendente"
        APPROVED = "approved", "Aprovado"
        REJECTED = "rejected", "Recusado"
        REFUNDED = "refunded", "Devolvido"

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="payments")
    provider_payment_id = models.CharField(max_length=80, unique=True)
    status = models.CharField("Situação", max_length=10, choices=Status)
    method = models.CharField("Forma", max_length=40, blank=True)
    amount = models.DecimalField("Valor", max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.provider_payment_id} {self.status}"
