from django import template

from apps.orders.services.whatsapp import size_label

register = template.Library()

register.filter(size_label)
