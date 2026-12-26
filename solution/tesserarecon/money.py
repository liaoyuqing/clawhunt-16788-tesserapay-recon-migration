import re

_DECIMAL = re.compile(r"^(0|[1-9][0-9]*)(?:\.([0-9]+))?$")


def parse_minor(text, exponent):
    """Parse an unsigned decimal string into integer minor units without floats."""
    if not isinstance(text, str):
        raise ValueError("amount must be a string")
    m = _DECIMAL.match(text)
    if not m:
        raise ValueError("invalid decimal: %r" % (text,))
    whole, frac = m.group(1), m.group(2) or ""
    if len(frac) > exponent:
        raise ValueError("too many decimal places for exponent %d: %r" % (exponent, text))
    if exponent == 0 and frac:
        raise ValueError("zero-decimal currency cannot carry a fraction: %r" % (text,))
    return int(whole) * (10 ** exponent) + (int(frac.ljust(exponent, "0")) if exponent else 0)


def parse_signed_minor(text, exponent):
    """Parse a signed decimal string into integer minor units without floats."""
    if not isinstance(text, str):
        raise ValueError("amount must be a string")
    if text.startswith("-"):
        return -parse_minor(text[1:], exponent)
    return parse_minor(text, exponent)


def format_minor(value, exponent):
    sign = "-" if value < 0 else ""
    v = abs(int(value))
    if exponent == 0:
        return sign + str(v)
    return "%s%d.%0*d" % (sign, v // (10 ** exponent), exponent, v % (10 ** exponent))
