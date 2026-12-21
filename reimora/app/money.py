"""Geld = Integer-Cent. Nur Decimal für Ein-/Ausgabe, nie float-Rechnung."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

CENT = Decimal("0.01")


def parse_cent(v) -> int:
    """Excel-Zahl (int/float), Decimal oder Text ('1.234,56', '12.95') → Cent."""
    if v is None or v == "":
        raise ValueError("Betrag fehlt")
    if isinstance(v, bool):
        raise ValueError("Betrag ungültig")
    if isinstance(v, int):
        return v * 100
    if isinstance(v, float):
        d = Decimal(repr(v)).quantize(CENT, rounding=ROUND_HALF_UP)
    elif isinstance(v, Decimal):
        d = v
    else:
        s = str(v).strip().replace("€", "").replace("\u00a0", "").replace(" ", "")
        if "," in s:
            s = s.replace(".", "").replace(",", ".")
        try:
            d = Decimal(s)
        except InvalidOperation:
            raise ValueError(f"Betrag ungültig: {v!r}")
    q = d.quantize(CENT, rounding=ROUND_HALF_UP)
    if q != d and not isinstance(v, float):
        raise ValueError(f"Betrag hat mehr als zwei Nachkommastellen: {v!r}")
    return int((q * 100).to_integral_value())


def fmt_cent(c: int | None) -> str:
    """Cent → '1.234,56' (ohne Währung)."""
    if c is None:
        return ""
    sign = "-" if c < 0 else ""
    c = abs(int(c))
    euro, cent = divmod(c, 100)
    return f"{sign}{euro:,}".replace(",", ".") + f",{cent:02d}"
