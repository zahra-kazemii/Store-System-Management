from datetime import datetime

from django.utils import timezone

try:  # jdatetime is optional; a built-in converter is used when it is absent.
    import jdatetime
except ImportError:
    jdatetime = None


def _gregorian_to_jalali(gy, gm, gd):
    """Convert a Gregorian date to Jalali (Shamsi), returning (year, month, day)."""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666 + (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100)
        + ((gy2 + 399) // 400) + gd + g_d_m[gm - 1]
    )
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + days // 31
        jd = 1 + days % 31
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + (days - 186) % 30
    return jy, jm, jd


def to_jalali(value):
    """Return a Jalali (Shamsi) date string like '1404/09/15'.

    Datetimes are converted to local time first, so the shown day matches the
    project time zone.
    """
    if value is None:
        return ''
    if isinstance(value, datetime):
        if timezone.is_aware(value):
            value = timezone.localtime(value)
        value = value.date()

    if jdatetime is not None:
        jalali = jdatetime.date.fromgregorian(date=value)
        return f'{jalali.year:04d}/{jalali.month:02d}/{jalali.day:02d}'

    jy, jm, jd = _gregorian_to_jalali(value.year, value.month, value.day)
    return f'{jy:04d}/{jm:02d}/{jd:02d}'
