from django.urls import path

from apps.panel.views import account, orders, products, shop

app_name = "panel"

urlpatterns = [
    path("entrar/", account.login, name="login"),
    path("sair/", account.logout, name="logout"),
    path("senha/", account.password, name="password"),
    path("", orders.order_list, name="orders"),
    path("pedidos/<uuid:order_id>/", orders.order_detail, name="order_detail"),
    path("pedidos/<uuid:order_id>/combinado/", orders.order_confirm, name="order_confirm"),
    path("pedidos/<uuid:order_id>/pago/", orders.order_paid, name="order_paid"),
    path("pedidos/<uuid:order_id>/entregue/", orders.order_delivered, name="order_delivered"),
    path("pedidos/<uuid:order_id>/cancelar/", orders.order_cancel, name="order_cancel"),
    path("pedidos/<uuid:order_id>/resolvido/", orders.order_resolve, name="order_resolve"),
    path("pedidos/<uuid:order_id>/apagar-dados/", orders.order_anonymize, name="order_anonymize"),
    path("produtos/", products.product_list, name="products"),
    path("produtos/novo/", products.product_create, name="product_create"),
    path("produtos/nova-cor/", products.colorway_row, name="colorway_row"),
    path("produtos/desenho/", products.sock_preview, name="sock_preview"),
    path("produtos/<int:product_id>/", products.product_edit, name="product_edit"),
    path("produtos/<int:product_id>/estoque/", products.product_stock, name="product_stock"),
    path("produtos/<int:product_id>/visivel/", products.product_visibility, name="product_visibility"),
    path("produtos/<int:product_id>/apagar/", products.product_delete, name="product_delete"),
    path("loja/", shop.shop_settings, name="settings"),
    path("loja/abrir/", shop.shop_opening, name="shop_opening"),
    path("loja/lugares/novo/", shop.point_create, name="point_create"),
    path("loja/lugares/<int:point_id>/", shop.point_edit, name="point_edit"),
    path("loja/lugares/<int:point_id>/apagar/", shop.point_delete, name="point_delete"),
]
