import secrets
import uuid
from decimal import Decimal

from django.db import models
from django.db.models import Q
from django.urls import reverse

from apps.catalog.models import Variant
from apps.store.models import MeetingPoint

CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_LENGTH = 6


def generate_order_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


class Order(models.Model):
    class Fulfillment(models.TextChoices):
        PICKUP = "pickup", "Vou buscar com o vendedor"
        MEETUP = "meetup", "O vendedor me entrega em um local combinado"

    class PaymentMethod(models.TextChoices):
        ONLINE = "online", "Pagar agora com Pix ou cartão"
        ARRANGED = "arranged", "Combinar o pagamento no WhatsApp"

    class Status(models.TextChoices):
        AWAITING_PAYMENT = "awaiting_payment", "Aguardando pagamento"
        PLACED = "placed", "Combinando a entrega"
        PAID = "paid", "Pago, combinando a entrega"
        DELIVERED = "delivered", "Entregue"
        CANCELLED = "cancelled", "Cancelado"
        EXPIRED = "expired", "Expirado"

    HOLDING_STATUSES = (Status.AWAITING_PAYMENT, Status.PLACED)
    OPEN_STATUSES = (Status.AWAITING_PAYMENT, Status.PLACED, Status.PAID)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField("Código", max_length=CODE_LENGTH, unique=True, default=generate_order_code, editable=False)
    checkout_key = models.UUIDField(unique=True, editable=False)
    status = models.CharField("Situação", max_length=20, choices=Status)
    fulfillment = models.CharField("Entrega", max_length=10, choices=Fulfillment)
    payment_method = models.CharField("Pagamento", max_length=10, choices=PaymentMethod)
    customer_name = models.CharField("Nome", max_length=100)
    customer_phone = models.CharField("WhatsApp do cliente", max_length=13)
    meeting_point = models.ForeignKey(
        MeetingPoint,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
        verbose_name="Lugar",
    )
    location_note = models.CharField("Bairro ou ponto de referência", max_length=140, blank=True)
    customer_note = models.CharField("Observação", max_length=280, blank=True)
    total = models.DecimalField("Total", max_digits=10, decimal_places=2)
    terms_version = models.CharField(max_length=10)
    terms_accepted_at = models.DateTimeField()
    reserved_until = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    needs_attention = models.BooleanField("Precisa de atenção", default=False)
    attention_reason = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "-created_at"], name="order_status_created_idx"),
            models.Index(
                fields=["reserved_until"],
                name="order_open_hold_idx",
                condition=Q(status__in=["awaiting_payment", "placed"]),
            ),
            models.Index(fields=["customer_phone"], name="order_phone_idx"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(total__gt=0), name="order_total_positive"),
        ]

    def __str__(self) -> str:
        return f"Pedido {self.code}"

    def get_absolute_url(self) -> str:
        return reverse("orders:detail", args=[self.id])


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    variant = models.ForeignKey(Variant, on_delete=models.SET_NULL, null=True, related_name="order_items")
    product_name = models.CharField(max_length=100)
    color_name = models.CharField(max_length=60)
    size = models.CharField(max_length=5)
    unit_price = models.DecimalField(max_digits=8, decimal_places=2)
    quantity = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="order_item_quantity_positive"),
        ]

    def __str__(self) -> str:
        return f"{self.quantity}x {self.product_name} {self.color_name} {self.size}"

    @property
    def subtotal(self) -> Decimal:
        return self.unit_price * self.quantity
