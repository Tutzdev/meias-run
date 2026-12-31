from django.conf import settings
from django.http import HttpRequest

from apps.store.models import StoreSettings


def store(request: HttpRequest) -> dict[str, object]:
    return {
        "store": StoreSettings.load(),
        "store_city": settings.STORE_CITY,
        "site_url": settings.SITE_URL,
    }
