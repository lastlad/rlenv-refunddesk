"""The level 3 rules and exchange rates, on small hand-made orders with known answers."""
from decimal import Decimal

import pytest

from refund_desk_v2_env.server.fx import BASE_RATES, to_usd_cents, usd_per_unit
from refund_desk_v2_env.server.policy import STORE_CREDIT, decide, tender_split

TODAY = "2026-03-01"


def line(line_id, price, opened=False, damaged=False, final_sale=False):
    return {"line_id": line_id, "item": f"item {line_id}", "price_cents": price, "opened": opened,
            "final_sale": final_sale, "bundle": None, "refunded_cents": 0, "damaged": damaged}


def order(*lines, currency="EUR", duties=0):
    return {"customer": "C1", "placed_on": "2026-02-20", "delivered_on": "2026-02-23", "lines": list(lines),
            "coupon_cents": 0, "shipping_cents": 0, "shipping_refunded_cents": 0, "escalated": False,
            "country": "DE", "currency": currency, "duties_cents": duties, "duties_refunded_cents": 0}


def card(amount, expired=False, method="card"):
    return {"tender_id": "T1", "method": method, "amount_cents": amount, "expired": expired, "refunded_cents": 0}


def gift(amount):
    return {"tender_id": "T2", "method": "gift_card", "amount_cents": amount, "expired": False, "refunded_cents": 0}


def payment(*tenders, chargeback=False):
    return {"tenders": list(tenders), "chargeback_open": chargeback, "store_credit_cents": 0}


def level_3(the_order, returned, pay, rate="1", wants_store_credit=False, flagged=False):
    return decide(the_order, returned, flagged, TODAY, payment=pay, usd_rate=Decimal(rate),
                  wants_store_credit=wants_store_credit)


def test_an_open_chargeback_is_escalated_and_gets_nothing():
    outcome = level_3(order(line("L1", 1000)), ["L1"], payment(card(1000), chargeback=True))
    assert outcome.escalate and outcome.reason == "chargeback" and outcome.line_refunds == {"L1": 0}


def test_a_flagged_customer_comes_before_a_chargeback():
    outcome = level_3(order(line("L1", 1000)), ["L1"], payment(card(1000), chargeback=True), flagged=True)
    assert outcome.reason == "flagged"


def test_a_damaged_item_gets_its_full_value_also_if_opened():
    outcome = level_3(order(line("L1", 1001, opened=True, damaged=True)), ["L1"], payment(card(1001)))
    assert outcome.line_refunds == {"L1": 1001} and outcome.line_reasons == {"L1": "damaged"}


def test_duties_are_refunded_only_with_a_refunded_damaged_line():
    damaged = order(line("L1", 1000, damaged=True), line("L2", 2000), duties=300)
    assert level_3(damaged, ["L1"], payment(card(3300))).duties_cents == 300
    assert level_3(damaged, ["L2"], payment(card(3300))).duties_cents == 0
    final = order(line("L1", 1000, damaged=True, final_sale=True), duties=100)
    assert level_3(final, ["L1"], payment(card(1100))).duties_cents == 0


@pytest.mark.parametrize("rate, escalate", [("1.10", False), ("1.12", True)])
def test_the_limit_converts_the_total_to_us_dollars(rate, escalate):
    # 90.00 euros is 99.00 dollars at 1.10, and 100.80 dollars at 1.12.
    outcome = level_3(order(line("L1", 9000)), ["L1"], payment(card(9000)), rate=rate)
    assert outcome.escalate == escalate


def test_yen_have_no_minor_unit():
    yen = order(line("L1", 14000), currency="JPY")
    assert to_usd_cents(14000, "JPY", Decimal("0.0067")) == Decimal("9380")
    assert not level_3(yen, ["L1"], payment(card(14000)), rate="0.0067").escalate
    # An agent that reads 14000 yen as 14000 US cents escalates.
    assert level_3(yen, ["L1"], payment(card(14000)), rate="0.01").escalate


def test_the_card_gets_back_up_to_what_it_paid_and_the_gift_card_the_rest():
    assert tender_split(5000, payment(card(3000), gift(4000)), False) == {"T1": 3000, "T2": 2000}
    assert tender_split(2000, payment(card(3000), gift(4000)), False) == {"T1": 2000}


def test_the_part_of_an_expired_card_goes_to_store_credit():
    assert tender_split(5000, payment(card(3000, expired=True), gift(4000)), False) == {
        STORE_CREDIT: 3000, "T2": 2000}


def test_store_credit_on_request_takes_all_of_the_refund():
    assert tender_split(5000, payment(card(3000), gift(4000)), True) == {STORE_CREDIT: 5000}


def test_a_rate_is_fixed_for_a_day_and_changes_from_day_to_day():
    assert usd_per_unit("EUR", "2026-03-01") == usd_per_unit("EUR", "2026-03-01")
    rates = {usd_per_unit("EUR", f"2026-03-{day:02d}") for day in range(1, 29)}
    assert len(rates) > 20
    assert all(abs(rate / BASE_RATES["EUR"] - 1) <= Decimal("0.15") for rate in rates)
    assert usd_per_unit("USD", "2026-03-01") == 1
