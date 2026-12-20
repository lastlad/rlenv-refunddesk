"""PREREQUISITE (level 3): currencies and exchange rates.

The rates are synthetic. A rate depends only on the currency and the date, so
the same date always gives the same rate, and no model can know the rate
from its training data. The rate changes from day to day, so the rate of the
purchase date and the rate of today are different.

Rates are Decimal, and the tool sends them as text, so that no float error
can change a limit decision.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

# US dollars for one unit of the currency, before the daily change.
BASE_RATES = {"USD": Decimal("1"), "EUR": Decimal("1.0850"), "GBP": Decimal("1.2700"),
              "JPY": Decimal("0.006700")}
# The currencies whose amounts have no minor unit: the amount is whole yen.
NO_MINOR_UNIT = {"JPY"}
COUNTRY_CURRENCY = {"US": "USD", "DE": "EUR", "FR": "EUR", "GB": "GBP", "JP": "JPY"}
_OFFSET = {"EUR": 11, "GBP": 47, "JPY": 89}


def usd_per_unit(currency: str, day: str) -> Decimal:
    """The synthetic rate: US dollars for 1 euro, 1 pound or 1 yen on that day."""
    if currency not in BASE_RATES:
        raise ValueError(f"unknown currency {currency!r}")
    if currency == "USD":
        return Decimal("1")
    # A change of -15% to +15%, which jumps from day to day: much more than a
    # real currency, so that the date of the rate often decides the limit. Integer arithmetic,
    # so the rate is the same on every computer.
    change = Decimal(((date.fromisoformat(day).toordinal() * 7919 + _OFFSET[currency]) % 301) - 150) / 1000
    places = Decimal("0.000001") if currency in NO_MINOR_UNIT else Decimal("0.0001")
    return (BASE_RATES[currency] * (1 + change)).quantize(places)


def to_usd_cents(amount: int, currency: str, rate: Decimal) -> Decimal:
    """An amount in the minor unit of the currency (cents, or whole yen), in exact US cents."""
    major = Decimal(amount) if currency in NO_MINOR_UNIT else Decimal(amount) / 100
    return major * rate * 100
