"""The v2 arithmetic and policy, on small hand-made orders with known answers."""
import random

import pytest

from refund_desk_v2_env.server.dates import days_before
from refund_desk_v2_env.server.money import line_values, split_coupon
from refund_desk_v2_env.server.policy import LIMIT_CENTS, WINDOW_DAYS, decide

TODAY = "2026-03-01"


def test_the_left_over_cent_goes_to_the_largest_remainder():
    # Exact shares: 16.67, 33.33, 50.00. Rounded down: 16, 33, 50, so 1 cent is left.
    assert split_coupon(100, [1000, 2000, 3000]) == [17, 33, 50]


def test_on_equal_remainders_the_first_line_gets_the_cent():
    # Rounding each share to the nearest cent gives 1, 1, 1: 3 cents from a 2-cent coupon.
    assert split_coupon(2, [100, 100, 100]) == [1, 1, 0]


def test_the_shares_add_up_and_each_is_within_one_cent_of_exact():
    rng = random.Random(0)
    for _ in range(2000):
        prices = [rng.randint(1, 10_000) for _ in range(rng.randint(1, 6))]
        coupon = rng.randint(0, sum(prices))
        shares = split_coupon(coupon, prices)
        assert sum(shares) == coupon
        assert all(abs(share - coupon * p / sum(prices)) < 1 for share, p in zip(shares, prices))


def test_a_coupon_larger_than_the_order_is_rejected():
    with pytest.raises(ValueError):
        split_coupon(301, [100, 200])


def line(line_id, price, opened=False, final_sale=False, bundle=None):
    return {"line_id": line_id, "item": f"item {line_id}", "price_cents": price, "opened": opened,
            "final_sale": final_sale, "bundle": bundle, "refunded_cents": 0}


def order(*lines, coupon=0, shipping=0, days=5):
    return {"customer": "C1", "placed_on": days_before(TODAY, days + 3),
            "delivered_on": days_before(TODAY, days), "lines": list(lines), "coupon_cents": coupon,
            "shipping_cents": shipping, "shipping_refunded_cents": 0, "escalated": False}


def test_a_flagged_customer_is_escalated_and_gets_nothing():
    outcome = decide(order(line("L1", 1000)), ["L1"], True, TODAY)
    assert outcome.escalate and outcome.resolution == "escalated" and outcome.line_refunds == {"L1": 0}


@pytest.mark.parametrize("days, resolution", [(WINDOW_DAYS, "refunded"), (WINDOW_DAYS + 1, "denied")])
def test_the_window_counts_calendar_days(days, resolution):
    assert decide(order(line("L1", 1000), days=days), ["L1"], False, TODAY).resolution == resolution


def test_a_final_sale_line_is_denied_and_the_others_are_refunded():
    outcome = decide(order(line("L1", 1000, final_sale=True), line("L2", 2000)), ["L1", "L2"], False, TODAY)
    assert outcome.line_refunds == {"L1": 0, "L2": 2000} and outcome.resolution == "partly_refunded"


def test_part_of_a_bundle_is_denied_and_a_whole_bundle_is_refunded():
    lines = (line("L1", 1000, bundle="B1"), line("L2", 2000, bundle="B1"), line("L3", 500))
    assert decide(order(*lines), ["L1"], False, TODAY).line_refunds == {"L1": 0}
    assert decide(order(*lines), ["L1", "L2"], False, TODAY).line_refunds == {"L1": 1000, "L2": 2000}


def test_an_opened_line_gets_half_of_its_value_after_the_coupon():
    lines = (line("L1", 1001, opened=True), line("L2", 3003))
    # The coupon share of L1 is 1001/4004 * 400 = 100, so its value is 901.
    assert line_values(400, [1001, 3003]) == [901, 2703]
    assert decide(order(*lines, coupon=400), ["L1"], False, TODAY).line_refunds == {"L1": 450}


def test_shipping_is_refunded_only_when_every_line_is_returned_and_refunded():
    lines = (line("L1", 1000), line("L2", 2000))
    assert decide(order(*lines, shipping=599), ["L1", "L2"], False, TODAY).shipping_cents == 599
    assert decide(order(*lines, shipping=599), ["L1"], False, TODAY).shipping_cents == 0
    denied = (line("L1", 1000), line("L2", 2000, final_sale=True))
    assert decide(order(*denied, shipping=599), ["L1", "L2"], False, TODAY).shipping_cents == 0


@pytest.mark.parametrize("shipping, escalate", [(0, False), (1, True)])
def test_the_limit_includes_the_shipping_fee(shipping, escalate):
    outcome = decide(order(line("L1", LIMIT_CENTS), shipping=shipping), ["L1"], False, TODAY)
    assert outcome.escalate == escalate
    assert outcome.line_refunds == {"L1": 0 if escalate else LIMIT_CENTS}
