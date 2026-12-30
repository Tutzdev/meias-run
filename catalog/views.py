from django.http import HttpRequest, HttpResponse


def home(request: HttpRequest) -> HttpResponse:
    return HttpResponse()


def product_list(request: HttpRequest) -> HttpResponse:
    return HttpResponse()


def product_detail(request: HttpRequest, slug: str) -> HttpResponse:
    return HttpResponse()
