from uuid import UUID

from django.http import HttpRequest, HttpResponse


def checkout(request: HttpRequest) -> HttpResponse:
    return HttpResponse()


def detail(request: HttpRequest, order_id: UUID) -> HttpResponse:
    return HttpResponse()
