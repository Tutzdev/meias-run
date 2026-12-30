from uuid import UUID

from django.http import HttpRequest, HttpResponse


def start(request: HttpRequest, order_id: UUID) -> HttpResponse:
    return HttpResponse()


def payment_return(request: HttpRequest, order_id: UUID) -> HttpResponse:
    return HttpResponse()


def webhook(request: HttpRequest) -> HttpResponse:
    return HttpResponse()
