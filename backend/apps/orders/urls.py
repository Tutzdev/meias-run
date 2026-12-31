from django.urls import path

from apps.orders import views

app_name = "orders"

urlpatterns = [
    path("finalizar/", views.checkout, name="checkout"),
    path("<uuid:order_id>/", views.detail, name="detail"),
]
