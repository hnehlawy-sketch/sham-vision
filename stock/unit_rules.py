from decimal import Decimal

from django.core.exceptions import ValidationError


MEASURED_UNITS = frozenset({'متر', 'ليتر', 'لتر'})
COUNTED_UNITS = frozenset({'عدد', 'قطعة', 'pieces', 'piece', 'pcs'})
DECIMAL_STEP = Decimal('0.0001')


def unit_key(label):
    return ' '.join(label.split()).casefold()


def whole_only(kind, unit):
    return kind == 'asset' or unit_key(unit) in COUNTED_UNITS


def validate_step(qty, allow_decimal, *, base=True):
    if qty != qty.to_integral_value() and not allow_decimal:
        raise ValidationError('الوحدة الأساسية تقبل عدداً صحيحاً فقط.' if base else 'الوحدة المختارة تقبل عدداً صحيحاً فقط.')
    if qty != qty.quantize(DECIMAL_STEP):
        raise ValidationError('التحويل ينتج أكثر من أربع خانات عشرية. لم تُقرّب الكمية ولم تُسجّل العملية.')
