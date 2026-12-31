from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from apps.panel.access import staff_required
from apps.panel.forms.shop import MeetingPointForm, StoreForm
from apps.panel.services.shop import missing_to_open
from apps.store.models import MeetingPoint, StoreSettings

NEW_POINT_PREFIX = "novo"


@staff_required
@require_http_methods(["GET", "HEAD", "POST"])
def shop_settings(request: HttpRequest) -> HttpResponse:
    form = StoreForm(request.POST if request.method == "POST" else None, instance=StoreSettings.load())

    if form.is_bound and form.is_valid():
        store = form.save(commit=False)
        store.save(update_fields=[*form.fields, "updated_at"])
        messages.success(request, "Dados da loja salvos.")
        return redirect("panel:settings")

    return _render_settings(request, form)


@staff_required
@require_POST
def shop_opening(request: HttpRequest) -> HttpResponse:
    store = StoreSettings.load()
    wants_open = request.POST.get("open") == "1"
    missing = missing_to_open(store) if wants_open else []

    if missing:
        messages.error(request, f"Para abrir a loja, preencha e salve antes: {', '.join(missing)}.")
        return redirect("panel:settings")

    store.accepting_orders = wants_open
    store.save(update_fields=["accepting_orders", "updated_at"])
    messages.success(request, "Loja aberta. Já dá para comprar no site." if wants_open else "Loja fechada.")
    return redirect("panel:settings")


@staff_required
@require_POST
def point_create(request: HttpRequest) -> HttpResponse:
    return _save_point(request, MeetingPointForm(request.POST, prefix=NEW_POINT_PREFIX))


@staff_required
@require_POST
def point_edit(request: HttpRequest, point_id: int) -> HttpResponse:
    point = get_object_or_404(MeetingPoint, id=point_id)
    return _save_point(request, MeetingPointForm(request.POST, instance=point, prefix=_point_prefix(point)))


@staff_required
@require_POST
def point_delete(request: HttpRequest, point_id: int) -> HttpResponse:
    point = get_object_or_404(MeetingPoint, id=point_id)

    if point.orders.exists():
        messages.error(request, f"{point.name} já foi usado em pedidos. Desmarque “Aparece no site” para esconder.")
    else:
        point.delete()
        messages.success(request, f"{point.name} foi apagado.")

    return redirect("panel:settings")


def _save_point(request: HttpRequest, form: MeetingPointForm) -> HttpResponse:
    if not form.is_valid():
        return _render_settings(request, StoreForm(instance=StoreSettings.load()), form)

    form.save()
    messages.success(request, "Lugar salvo.")
    return redirect("panel:settings")


def _render_settings(
    request: HttpRequest,
    form: StoreForm,
    failed_point: MeetingPointForm | None = None,
) -> HttpResponse:
    forms = {
        point.id: MeetingPointForm(instance=point, prefix=_point_prefix(point)) for point in MeetingPoint.objects.all()
    }
    new_point = MeetingPointForm(prefix=NEW_POINT_PREFIX)

    if failed_point and failed_point.instance.pk:
        forms[failed_point.instance.pk] = failed_point
    elif failed_point:
        new_point = failed_point

    context = {
        "form": form,
        "missing": missing_to_open(StoreSettings.load()),
        "point_forms": forms.values(),
        "new_point": new_point,
    }
    return render(request, "panel/settings.html", context)


def _point_prefix(point: MeetingPoint) -> str:
    return f"lugar-{point.pk}"
