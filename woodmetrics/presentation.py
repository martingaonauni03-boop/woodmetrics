"""Formato de números y fechas para las pantallas; no modifica los cálculos."""

from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from datetime import datetime, timezone, timedelta


def number_label(value):
    try:
        number = Decimal(str(value))
        if not number.is_finite():
            return '—'
        rounded = number.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        if number > 0 and rounded == 0:
            return '<0.01'
        if rounded == 0:
            return '0'
        return format(rounded, 'f').rstrip('0').rstrip('.')
    except (InvalidOperation, ValueError, TypeError):
        return '—'


def input_number(value):
    """Quita ceros decimales sin redondear el valor que se va a editar."""
    try:
        return format(Decimal(str(value)).normalize(), 'f')
    except (InvalidOperation, ValueError, TypeError):
        return value


def date_label(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone(timedelta(hours=-5))).strftime('%d/%m/%Y')
