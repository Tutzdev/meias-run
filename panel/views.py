from uuid import UUID

from django.http import HttpRequest, HttpResponse


def login(request: HttpRequest) -> HttpResponse:
    return HttpResponse()


def logout(request: HttpRequest) -> HttpResponse:
    return HttpResponse()


def orders(request: HttpRequest) -> HttpResponse:
    return HttpResponse()


def order_detail(request: HttpRequest, order_id: UUID) -> HttpResponse:
    return HttpResponse()


def products(request: HttpRequest) -> HttpResponse:
    return HttpResponse()


def product_create(request: HttpRequest) -> HttpResponse:
    return HttpResponse()


def product_edit(request: HttpRequest, product_id: int) -> HttpResponse:
    return HttpResponse()


def shop_settings(request: HttpRequest) -> HttpResponse:
    return HttpResponse()
