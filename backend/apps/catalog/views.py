from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_safe
from django.views.decorators.vary import vary_on_headers

from apps.catalog.filter_links import category_links, size_links
from apps.catalog.models import Product
from apps.catalog.services.product_page import build_product_page
from apps.catalog.services.showcase import NO_FILTERS, filter_categories, filter_sizes, parse_filters, product_cards
from apps.store.models import MeetingPoint

HOME_PRODUCT_LIMIT = 8


@require_safe
def home(request: HttpRequest) -> HttpResponse:
    context = {
        "cards": product_cards(limit=HOME_PRODUCT_LIMIT),
        "sizes": size_links(filter_sizes(), NO_FILTERS)[1:],
        "meeting_points": MeetingPoint.objects.filter(is_active=True),
    }
    return render(request, "catalog/home.html", context)


@require_safe
@vary_on_headers("HX-Request")
def product_list(request: HttpRequest) -> HttpResponse:
    filters = parse_filters(request.GET.get("categoria", ""), request.GET.get("tamanho", ""))
    context = {
        "filters": filters,
        "cards": product_cards(filters),
        "filter_groups": [
            ("Tipo", category_links(filter_categories(), filters)),
            ("Tamanho", size_links(filter_sizes(), filters)),
        ],
    }
    return render(request, _template_for(request, "catalog/list.html", "catalog/_results.html"), context)


@require_safe
@vary_on_headers("HX-Request")
def product_detail(request: HttpRequest, slug: str) -> HttpResponse:
    product = get_object_or_404(
        Product.objects.select_related("category").prefetch_related("colorways__variants"),
        slug=slug,
        is_active=True,
    )

    if not product.colorways.all():
        raise Http404

    context = {
        "page": build_product_page(
            product,
            colorway_id=_query_id(request, "cor"),
            chosen_variant_id=_query_id(request, "variant"),
        ),
        "quantities": range(1, settings.ORDER_MAX_UNITS_PER_ITEM + 1),
        "chosen_quantity": _query_id(request, "quantity") or 1,
    }
    return render(request, _template_for(request, "catalog/product.html", "catalog/_choice.html"), context)


def _template_for(request: HttpRequest, full: str, partial: str) -> str:
    is_swap = request.htmx and not request.htmx.history_restore_request
    return partial if is_swap else full


def _query_id(request: HttpRequest, name: str) -> int | None:
    value = request.GET.get(name, "")
    return int(value) if value.isascii() and value.isdigit() else None
