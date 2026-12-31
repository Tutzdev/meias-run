from django import template

TONE_COUNT = 4

register = template.Library()


@register.filter
def tone(product_id: int | None) -> str:
    return f"tom-{(product_id or 0) % TONE_COUNT}"
