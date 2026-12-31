from django import template

from apps.orders.services.whatsapp import contact_link

register = template.Library()


@register.simple_tag
def whatsapp_contact_link() -> str:
    return contact_link()
