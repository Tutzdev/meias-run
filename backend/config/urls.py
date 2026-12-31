from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path

urlpatterns = [
    path("", include("apps.catalog.urls")),
    path("", include("apps.store.urls")),
    path("carrinho/", include("apps.cart.urls")),
    path("pedido/", include("apps.orders.urls")),
    path("pagamento/", include("apps.payments.urls")),
    path("painel/", include("apps.panel.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
