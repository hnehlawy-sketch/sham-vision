from django import template
from decimal import Decimal

register=template.Library()

@register.filter
def quantity_text(value):
    if value is None: return ''
    text=format(Decimal(value),'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text
