"""Length parsing and formatting. Internal unit: inches (float)."""
import math
import re

class UnitError(ValueError):
    pass

_FT_IN = re.compile(r"""^\s*(?P<ft>-?\d+(?:\.\d+)?)\s*(?:'|ft|feet|foot)\s*(?:-?\s*(?P<inch>\d+(?:\.\d+)?)(?:\s+(?P<num>\d+)/(?P<den>\d+))?\s*(?:"|in|inch|inches)?)?\s*$""", re.I)
_IN = re.compile(r"""^\s*(?P<v>-?\d+(?:\.\d+)?)(?:\s+(?P<num>\d+)/(?P<den>\d+))?\s*(?:"|in|inch|inches)\s*$""", re.I)
_METRIC = re.compile(r"^\s*(?P<v>-?\d+(?:\.\d+)?)\s*(?P<u>mm|cm|m)\s*$", re.I)
_BARE = re.compile(r"^\s*(?P<v>-?\d+(?:\.\d+)?)\s*$")

def parse_length(value, default_unit=None, field="value"):
    """Return (inches, warnings). Raises UnitError on anything ambiguous.

    A bare number is only accepted when default_unit is given ("ft" or "in");
    this blocks the classic feet/inches mix-up at the door.
    """
    warnings = []
    if value is None or (isinstance(value, str) and not value.strip()):
        raise UnitError(f"{field}: missing measurement")
    if isinstance(value, (int, float)):
        value = str(value)
    s = str(value).strip().replace("\u2019", "'").replace("\u201d", '"').replace("''", '"')
    m = _METRIC.match(s)
    if m:
        v = float(m.group("v")); u = m.group("u").lower()
        mm = v * {"mm": 1, "cm": 10, "m": 1000}[u]
        inches = mm / 25.4
        warnings.append(f"{field}: metric value {s} converted to {fmt_ftin(inches)}")
        return _check(inches, field, warnings)
    m = _FT_IN.match(s)
    if m:
        ft = float(m.group("ft"))
        inch = float(m.group("inch") or 0)
        if m.group("num"):
            inch += float(m.group("num")) / float(m.group("den"))
        if inch >= 12:
            raise UnitError(f"{field}: '{s}' has {inch} inches; inches must be under 12")
        return _check(ft * 12 + (inch if ft >= 0 else -inch), field, warnings)
    m = _IN.match(s)
    if m:
        inch = float(m.group("v"))
        if m.group("num"):
            inch += float(m.group("num")) / float(m.group("den"))
        return _check(inch, field, warnings)
    m = _BARE.match(s)
    if m:
        v = float(m.group("v"))
        if default_unit == "ft":
            if v > 60:
                warnings.append(f"{field}: bare value {s} read as feet ({fmt_ftin(v*12)}); it looks like inches - confirm")
            return _check(v * 12, field, warnings)
        if default_unit == "in":
            if 0 < v < 8:
                warnings.append(f"{field}: bare value {s} read as inches; it looks like feet - confirm")
            return _check(v, field, warnings)
        raise UnitError(f"{field}: '{s}' has no unit; write 12'-6\", 150in, or 3.8m")
    raise UnitError(f"{field}: can't read '{s}' as a length")

def _check(inches, field, warnings):
    if math.isnan(inches) or math.isinf(inches):
        raise UnitError(f"{field}: not a number")
    if inches < 0:
        raise UnitError(f"{field}: negative length")
    return inches, warnings

def fmt_ftin(inches, precision=0.25):
    """Architectural format, rounded to `precision` inches: 12'-6 1/2\"."""
    neg = inches < 0
    inches = abs(inches)
    q = round(inches / precision) * precision
    ft = int(q // 12)
    rem = q - ft * 12
    whole = int(rem)
    frac = rem - whole
    frac_txt = ""
    if frac > 1e-9:
        den = int(round(1 / precision))
        num = int(round(frac * den))
        g = math.gcd(num, den)
        frac_txt = f" {num//g}/{den//g}"
    out = f"{ft}'-{whole}{frac_txt}\""
    return ("-" if neg else "") + out

def ftin_to_inches(txt):
    """Inverse of fmt_ftin (for scale-accuracy tests)."""
    return parse_length(txt)[0]


def fmt_in(x):
    """Inches with a fraction, code style: 8.25 -> 8-1/4\" (to the nearest 1/8in)."""
    e = round(x * 8); w, f = divmod(e, 8)
    if not f: return f'{w}"'
    from math import gcd
    g = gcd(f, 8); return f'{w}-{f // g}/{8 // g}"'
