from django.urls import path

from apps.cart import views

app_name = "cart"

urlpatterns = [
    path("", views.detail, name="detail"),
    path("adicionar/", views.add, name="add"),
    path("atualizar/", views.update, name="update"),
    path("remover/", views.remove, name="remove"),
]
