"""Server-side SVG barcode rendering (Code 128) with no external assets.

The internal barcodes are 13 digits but do not carry an EAN-13 check digit, so
they are drawn with Code 128 (which has no such requirement) instead of EAN-13.
The barcode is rendered as an SVG on the server and inlined into the page, so
the app keeps working on an offline local network without any CDN.
"""

import re
from io import BytesIO

import barcode
from barcode.writer import SVGWriter

# Default look of the barcode SVG (measurements in millimetres).
BARCODE_OPTIONS = {
    'module_width': 0.2,
    'module_height': 10.0,
    'font_size': 6,
    'text_distance': 2.0,
    'quiet_zone': 2.0,
}

_SIZE_RE = re.compile(r'width="([0-9.]+)mm"\s+height="([0-9.]+)mm"')


def render_barcode_svg(code):
    """Return the barcode for ``code`` as an inline-ready ``<svg>`` string.

    An empty string is returned when the value cannot be drawn (for example a
    non-ASCII barcode), so a bad barcode never breaks the page.
    """
    if not code:
        return ''

    buffer = BytesIO()
    try:
        barcode.get('code128', str(code), writer=SVGWriter()).write(
            buffer, options=dict(BARCODE_OPTIONS),
        )
    except Exception:
        # python-barcode raises for values Code 128 cannot encode.
        return ''

    svg = buffer.getvalue().decode('utf-8')
    # Drop the XML declaration and DOCTYPE; keep only the <svg> element.
    svg = svg[svg.find('<svg'):].strip()

    # Replace the fixed mm size with a viewBox so the SVG scales to the label.
    match = _SIZE_RE.search(svg)
    if match:
        width, height = match.group(1), match.group(2)
        svg = svg.replace(
            match.group(0),
            f'viewBox="0 0 {width} {height}" preserveAspectRatio="xMidYMid meet"',
            1,
        )
    return svg
