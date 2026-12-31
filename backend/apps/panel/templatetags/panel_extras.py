from collections.abc import Mapping
from decimal import Decimal

from django import template
from django.utils.formats import number_format

from apps.panel.forms.shop import format_phone

register = template.Library()


@register.filter
def reais(value: Decimal) -> str:
    return f"R$ {number_format(value, decimal_pos=2, force_grouping=True)}"


@register.filter
def phone(number: str) -> str:
    return format_phone(number)


@register.filter
def get(mapping: Mapping[int, int], key: int) -> int | None:
    return mapping.get(key)
