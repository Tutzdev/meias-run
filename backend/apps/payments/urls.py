from django.urls import path

from apps.payments import views

app_name = "payments"

urlpatterns = [
    path("webhook/", views.webhook, name="webhook"),
    path("<uuid:order_id>/iniciar/", views.start, name="start"),
    path("<uuid:order_id>/retorno/", views.payment_return, name="return"),
]
