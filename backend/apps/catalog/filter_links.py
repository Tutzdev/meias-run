from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import urlencode

from django.urls import reverse

from apps.catalog.models import Category, Variant
from apps.catalog.services.showcase import Filters


@dataclass(frozen=True)
class FilterLink:
    key: str
    label: str
    url: str
    is_active: bool


def category_links(categories: Iterable[Category], filters: Filters) -> list[FilterLink]:
    return [
        FilterLink("todas", "Todas", _list_url("", filters.size), filters.category is None),
        *(
            FilterLink(
                category.slug, category.name, _list_url(category.slug, filters.size), category == filters.category
            )
            for category in categories
        ),
    ]


def size_links(sizes: Iterable[Variant.Size], filters: Filters) -> list[FilterLink]:
    slug = filters.category.slug if filters.category else ""

    return [
        FilterLink("todos-tamanhos", "Todos os tamanhos", _list_url(slug, None), filters.size is None),
        *(FilterLink(size.value, str(size.label), _list_url(slug, size.value), size == filters.size) for size in sizes),
    ]


def _list_url(category_slug: str, size: str | None) -> str:
    query = {name: value for name, value in (("categoria", category_slug), ("tamanho", size)) if value}
    url = reverse("catalog:list")
    return f"{url}?{urlencode(query)}" if query else url
