from django import template
from django.utils.safestring import mark_safe

from products.barcode_utils import render_barcode_svg

register = template.Library()


@register.filter
def thousands(value):
    """Format a number with thousands separators: 1500000 -> 1,500,000."""
    try:
        return f'{int(value):,}'
    except (TypeError, ValueError):
        return value


@register.filter
def barcode_svg(value):
    """Render a barcode value as an inline, print-ready SVG (Code 128)."""
    return mark_safe(render_barcode_svg(value))
