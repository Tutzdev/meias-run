from django import template

from orders.services.whatsapp import contact_link

register = template.Library()


@register.simple_tag
def whatsapp_contact_link() -> str:
    return contact_link()
