from django.urls import path

from panel import views

app_name = "panel"

urlpatterns = [
    path("entrar/", views.login, name="login"),
    path("sair/", views.logout, name="logout"),
    path("", views.orders, name="orders"),
    path("pedidos/<uuid:order_id>/", views.order_detail, name="order_detail"),
    path("produtos/", views.products, name="products"),
    path("produtos/novo/", views.product_create, name="product_create"),
    path("produtos/<int:product_id>/", views.product_edit, name="product_edit"),
    path("loja/", views.shop_settings, name="settings"),
]
