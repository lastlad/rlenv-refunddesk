"""PREREQUISITE: the money arithmetic of the policy, in whole cents.

A coupon on an order is split over the lines of the order. Shares in exact
proportion are fractions of a cent, so the policy says exactly how to round
them. This is the largest remainder method: every line gets its rounded-down
share, and the cents that remain go, one each, to the lines with the largest
remainders. The shares then add up to the coupon, with no cent lost or made.

This is where models make mistakes: most rounding methods are close, and an
answer that is 1 cent off is still wrong.
"""
from __future__ import annotations


def split_coupon(coupon_cents: int, prices_cents: list[int]) -> list[int]:
    """Each line's share of the coupon, in the order of the lines.

    On equal remainders, the line that comes first gets the cent.
    """
    if coupon_cents == 0:
        return [0] * len(prices_cents)
    total = sum(prices_cents)
    if not 0 < coupon_cents <= total:
        raise ValueError("a coupon must be more than 0 and not more than the order total")
    # The exact share of line i is coupon * price_i / total. Keep the numerators
    # as integers, so that the remainders compare exactly, with no float error.
    numerators = [coupon_cents * price for price in prices_cents]
    shares = [n // total for n in numerators]
    left_over = coupon_cents - sum(shares)
    by_remainder = sorted(range(len(prices_cents)), key=lambda i: (-(numerators[i] % total), i))
    for i in by_remainder[:left_over]:
        shares[i] += 1
    return shares


def line_values(coupon_cents: int, prices_cents: list[int]) -> list[int]:
    """What each line cost the customer: its price minus its share of the coupon."""
    return [price - share for price, share in zip(prices_cents, split_coupon(coupon_cents, prices_cents))]
