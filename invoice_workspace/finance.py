"""Deterministic Decimal precision, independent of a calling thread's context."""

from decimal import Context, localcontext
from functools import wraps


def financial_arithmetic(function):
    @wraps(function)
    def calculate(*args, **kwargs):
        # Validated 18/20-digit fields, products, taxes and 500-line sums
        # require more precision than Decimal's default 28 significant digits.
        with localcontext(Context(prec=80)):
            return function(*args, **kwargs)

    return calculate
