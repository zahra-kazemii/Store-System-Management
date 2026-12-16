from django import template

from inventory.utils import to_jalali

register = template.Library()


@register.filter
def jalali(value):
    """Show a date/datetime as a Jalali (Shamsi) date."""
    return to_jalali(value)


@register.filter
def absolute(value):
    """Absolute value, used to show the outgoing amount as a positive number."""
    try:
        return abs(value)
    except TypeError:
        return value
