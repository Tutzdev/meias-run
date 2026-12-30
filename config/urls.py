from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path

urlpatterns = [
    path("", include("catalog.urls")),
    path("", include("store.urls")),
    path("carrinho/", include("cart.urls")),
    path("pedido/", include("orders.urls")),
    path("pagamento/", include("payments.urls")),
    path("painel/", include("panel.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
