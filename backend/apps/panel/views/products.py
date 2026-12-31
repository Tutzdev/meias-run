from collections.abc import Iterable

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Prefetch, QuerySet, Sum
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.catalog.models import Colorway, Product, Variant
from apps.panel.access import staff_required
from apps.panel.forms.products import (
    COLORWAY_PREFIX,
    MAX_COLORWAYS,
    BaseColorwayFormSet,
    ColorwayFormSet,
    ProductForm,
    SockForm,
    StockForm,
    copied_colorway,
    copied_product,
)
from apps.panel.services.products import HeldByOpenOrders, delete_product, save_product
from apps.panel.services.stock import StockSurprise, apply_edits, reserved_units

PRODUCTS_PER_PAGE = 20
require_form_method = require_http_methods(["GET", "HEAD", "POST"])


@staff_required
@require_GET
def product_list(request: HttpRequest) -> HttpResponse:
    page = Paginator(_listed_products(), PRODUCTS_PER_PAGE).get_page(request.GET.get("pagina"))
    return render(request, "panel/products.html", {"page": page})


@staff_required
@require_form_method
def product_create(request: HttpRequest) -> HttpResponse:
    source = _find_copied(request.GET.get("copiar", ""))

    if request.method == "POST" or source is None:
        return _product_form(request, Product())

    form = ProductForm(instance=Product(), initial=copied_product(source))
    colorways = ColorwayFormSet(instance=Product(), prefix=COLORWAY_PREFIX, initial=[copied_colorway(source)])
    context = _form_context(form, colorways, has_photos=False) | {"copied_from": source}
    return render(request, "panel/product_form.html", context)


@staff_required
@require_form_method
def product_edit(request: HttpRequest, product_id: int) -> HttpResponse:
    return _product_form(request, get_object_or_404(Product, id=product_id))


@staff_required
@require_POST
def product_delete(request: HttpRequest, product_id: int) -> HttpResponse:
    product = get_object_or_404(Product.objects.select_related("category"), id=product_id)

    try:
        delete_product(product)
    except HeldByOpenOrders as error:
        messages.error(request, _held_message(error))
        return redirect("panel:product_edit", product_id)

    messages.success(request, f"{product.name} foi apagada.")
    return redirect("panel:products")


@staff_required
@require_POST
def product_visibility(request: HttpRequest, product_id: int) -> HttpResponse:
    product = get_object_or_404(_listed_products(), id=product_id)
    product.is_active = request.POST.get("visible") == "1"
    product.save(update_fields=["is_active", "updated_at"])

    if request.htmx:
        return render(request, "panel/_product_row.html", {"product": product})

    return redirect("panel:products")


@staff_required
@require_form_method
def product_stock(request: HttpRequest, product_id: int) -> HttpResponse:
    product = get_object_or_404(Product, id=product_id)

    if not request.htmx:
        return redirect("panel:product_edit", product_id)

    variants = _variants_of(product)
    form = StockForm(variants, request.POST if request.method == "POST" else None)
    saved = form.is_bound and form.is_valid()
    surprises = apply_edits(form.edits()) if saved else []

    if saved:
        variants = _variants_of(product)
        form = StockForm(variants)

    context = {
        "product": product,
        "form": form,
        "reserved": reserved_units([variant.id for variant in variants]),
        "saved": saved,
        "surprises": surprises,
        "total_stock": sum(variant.stock for variant in variants),
    }
    return render(request, "panel/_stock.html", context)


@staff_required
@require_GET
def colorway_row(request: HttpRequest) -> HttpResponse:
    index = request.GET.get(f"{COLORWAY_PREFIX}-TOTAL_FORMS", "")

    if not index.isdecimal() or int(index) >= MAX_COLORWAYS:
        return HttpResponseBadRequest()

    colorways = ColorwayFormSet(instance=Product(), prefix=COLORWAY_PREFIX)
    context = {
        "form": colorways.blank_form(int(index)),
        "total_forms": int(index) + 1,
        "can_add": int(index) + 1 < MAX_COLORWAYS,
    }
    return render(request, "panel/_colorway_added.html", context)


@staff_required
@require_GET
def sock_preview(request: HttpRequest) -> HttpResponse:
    form = SockForm(request.GET, prefix=request.GET.get("prefix"))

    if not form.is_valid():
        return HttpResponseBadRequest()

    return render(request, "catalog/_sock.html", {"colorway": form.instance, "uid": form.prefix})


def _product_form(request: HttpRequest, product: Product) -> HttpResponse:
    data, files = (request.POST, request.FILES) if request.method == "POST" else (None, None)
    form = ProductForm(data, instance=product)
    colorways = ColorwayFormSet(
        data,
        files,
        instance=product,
        prefix=COLORWAY_PREFIX,
        queryset=Colorway.objects.prefetch_related("variants"),
    )

    if data is not None and all([form.is_valid(), colorways.is_valid()]):
        try:
            surprises = save_product(form.instance, form.cleaned_data["new_category"], colorways.drafts())
        except HeldByOpenOrders as error:
            form.add_error(None, _held_message(error))
        else:
            messages.success(request, f"{form.instance.name} foi salva.")
            _warn_about(request, surprises)
            return redirect("panel:products")

    return render(request, "panel/product_form.html", _form_context(form, colorways, has_photos=bool(files)))


def _form_context(form: ProductForm, colorways: BaseColorwayFormSet, has_photos: bool) -> dict[str, object]:
    return {
        "form": form,
        "colorways": colorways,
        "product": form.instance,
        "reserved": reserved_units(colorways.variant_ids()),
        "can_add": colorways.total_form_count() < MAX_COLORWAYS,
        "must_pick_photos_again": has_photos,
    }


def _find_copied(product_id: str) -> Product | None:
    return Product.objects.filter(id=product_id).first() if product_id.isdecimal() else None


def _listed_products() -> QuerySet[Product]:
    return (
        Product.objects.select_related("category")
        .prefetch_related(Prefetch("colorways", Colorway.objects.order_by("position", "id")))
        .annotate(total_stock=Sum("colorways__variants__stock", default=0))
        .order_by("-created_at", "id")
    )


def _variants_of(product: Product) -> list[Variant]:
    return list(
        Variant.objects.filter(colorway__product=product)
        .select_related("colorway")
        .order_by("colorway__position", "colorway_id", "size")
    )


def _warn_about(request: HttpRequest, surprises: Iterable[StockSurprise]) -> None:
    for surprise in surprises:
        messages.warning(request, str(surprise))


def _held_message(error: HeldByOpenOrders) -> str:
    return (
        f"Não dá para tirar agora, porque há pedido em aberto com esta meia: {', '.join(error.codes)}. "
        "Termine ou cancele o pedido antes. Se só quer parar de vender, esconda a meia do site."
    )
