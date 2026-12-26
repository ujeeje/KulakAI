from decimal import Decimal, InvalidOperation
from django import template

register = template.Library()


@register.filter(name="idr")
def idr(value):
    """Format angka ke Rupiah Indonesia (contoh: Rp 3.720.000)."""
    if value is None or value == "":
        return "Rp 0"
    try:
        dec = Decimal(str(value)).quantize(Decimal("1"))
    except (InvalidOperation, ValueError, TypeError):
        return f"Rp {value}"
    sign = "-" if dec < 0 else ""
    formatted = f"{abs(int(dec)):,}".replace(",", ".")
    return f"{sign}Rp {formatted}"


@register.filter(name="qty")
def qty(value):
    """Format kuantitas desimal dengan pemisah koma khas Indonesia tanpa nol berlebih."""
    if value is None or value == "":
        return "0"
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return str(value)
    normalized = dec.normalize()
    text = format(normalized, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


@register.filter(name="dict_get")
def dict_get(mapping, key):
    """Ambil nilai dari dict di dalam template dengan aman."""
    if not isinstance(mapping, dict):
        return ""
    return mapping.get(str(key), mapping.get(key, ""))
