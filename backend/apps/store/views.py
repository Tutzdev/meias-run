from datetime import timedelta

from django.conf import settings
from django.db import Error, connection
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.catalog.models import Product
from apps.orders.services.whatsapp import contact_link
from apps.payments.services.checkout import online_payment_enabled
from apps.store.legal import TERMS_UPDATED_ON, describe_duration
from apps.store.models import MeetingPoint

PLAIN_TEXT = "text/plain; charset=utf-8"


@require_safe
def how_it_works(request: HttpRequest) -> HttpResponse:
    context = {
        "meeting_points": MeetingPoint.objects.filter(is_active=True),
        "online_payment": online_payment_enabled(),
    }
    return render(request, "store/how_it_works.html", context)


@require_safe
def terms(request: HttpRequest) -> HttpResponse:
    context = {
        "updated_on": TERMS_UPDATED_ON,
        "online_hold": describe_duration(settings.ORDER_ONLINE_HOLD),
        "arranged_hold": describe_duration(settings.ORDER_ARRANGED_HOLD),
        "contact_url": contact_link(),
    }
    return render(request, "store/terms.html", context)


@require_safe
def privacy(request: HttpRequest) -> HttpResponse:
    context = {
        "updated_on": TERMS_UPDATED_ON,
        "session_days": timedelta(seconds=settings.SESSION_COOKIE_AGE).days,
        "contact_url": contact_link(),
    }
    return render(request, "store/privacy.html", context)


@require_safe
def robots(request: HttpRequest) -> HttpResponse:
    return render(request, "store/robots.txt", content_type=PLAIN_TEXT)


@require_safe
def sitemap(request: HttpRequest) -> HttpResponse:
    products = Product.objects.filter(is_active=True).only("slug", "updated_at")
    return render(request, "store/sitemap.xml", {"products": products}, content_type="application/xml")


@never_cache
@require_safe
def health(request: HttpRequest) -> HttpResponse:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Error:
        return HttpResponse("unavailable", status=503, content_type=PLAIN_TEXT)

    return HttpResponse("ok", content_type=PLAIN_TEXT)
