"""PREREQUISITE: the v2 refund policy and the answer key.

A v2 ticket asks to return one or more lines of one order. The policy decides
each line, then the shipping fee, then checks the limit for the whole ticket:

  1. customer flagged for fraud              -> escalate the order, refund nothing
  2. for each line that the customer returns:
     a. delivered more than 30 days ago      -> deny the line
     b. the line is final sale               -> deny the line
     c. part of a bundle, not all returned   -> deny the line
     d. opened                               -> refund half the line value
     e. otherwise                            -> refund the line value
     line value = price minus the line's share of the coupon (see money.py)
  3. every line of the order returned and refunded -> refund the shipping fee too
  4. total refund over $100                  -> escalate the order, refund nothing

`decide()` uses only what the tools show to an agent. The answer key and the
scripted agents in evals/baselines.py both call it, which shows that a ticket
can be solved from the tool results alone.

The rulebook text grows with the level: level N contains the rules of levels
1 to N. Text that a level adds never changes the text of a lower level, so
the tickets of a lower level stay the same.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Callable

from .dates import days_between
from .money import split_coupon

WINDOW_DAYS = 30
LIMIT_CENTS = 100_00
RESOLUTIONS = ("refunded", "partly_refunded", "denied", "escalated")
LEVELS = (1,)   # the levels that are built; levels 2 to 4 come later


@dataclass(frozen=True)
class Outcome:
    """The correct result of a ticket."""
    line_refunds: dict      # line_id -> cents, for each line the customer returns; 0 if denied
    line_reasons: dict      # line_id -> full, half, outside_window, final_sale or partial_bundle
    shipping_cents: int     # the shipping refund
    escalate: bool
    reason: str             # flagged, over_limit or lines
    resolution: str         # one of RESOLUTIONS: the correct reply


def decide(order: dict, returned: list[str], flagged: bool, today: str,
           split: Callable[[int, list[int]], list[int]] = split_coupon) -> Outcome:
    """Apply the policy to one order, as `lookup_order` shows it.

    `returned` is the line ids that the customer asks to return. `split` is
    the coupon split; the baselines change it to show the cost of an error.
    """
    lines = order["lines"]
    shares = split(order["coupon_cents"], [line["price_cents"] for line in lines])
    value = {line["line_id"]: line["price_cents"] - share for line, share in zip(lines, shares)}
    old = days_between(order["delivered_on"], today) > WINDOW_DAYS

    refunds, reasons = {}, {}
    for line in lines:
        line_id = line["line_id"]
        if line_id not in returned:
            continue
        bundle = [other["line_id"] for other in lines if line["bundle"] and other["bundle"] == line["bundle"]]
        if old:
            refunds[line_id], reasons[line_id] = 0, "outside_window"
        elif line["final_sale"]:
            refunds[line_id], reasons[line_id] = 0, "final_sale"
        elif not set(bundle) <= set(returned):
            refunds[line_id], reasons[line_id] = 0, "partial_bundle"
        elif line["opened"]:
            refunds[line_id], reasons[line_id] = value[line_id] // 2, "half"
        else:
            refunds[line_id], reasons[line_id] = value[line_id], "full"

    every_line_refunded = len(refunds) == len(lines) and all(refunds.values())
    shipping = order["shipping_cents"] if every_line_refunded else 0

    if flagged:
        return Outcome({k: 0 for k in refunds}, reasons, 0, True, "flagged", "escalated")
    if sum(refunds.values()) + shipping > LIMIT_CENTS:
        return Outcome({k: 0 for k in refunds}, reasons, 0, True, "over_limit", "escalated")
    paid = [k for k, cents in refunds.items() if cents]
    resolution = ("refunded" if len(paid) == len(refunds) else
                  "denied" if not paid else "partly_refunded")
    return Outcome(refunds, reasons, shipping, False, "lines", resolution)


def final_database(orders: dict, order_id: str, outcome: Outcome) -> dict:
    """The database as it must be after a correct agent finishes the ticket."""
    db = copy.deepcopy(orders)
    order = db[order_id]
    for line in order["lines"]:
        line["refunded_cents"] = outcome.line_refunds.get(line["line_id"], 0)
    order["shipping_refunded_cents"] = outcome.shipping_cents
    order["escalated"] = outcome.escalate
    return db


def rulebook(today: str) -> str:
    """The policy as text, for the agent. The tools describe themselves through MCP."""
    window, limit = WINDOW_DAYS, LIMIT_CENTS
    return f"""You are a refund desk agent. Today is {today}.
A customer asks to return one or more items of one order. Customers name the
items, not the order or the line: find the order with list_orders, then read
it with lookup_order. Each item is one line of the order.

Policy:
1. Customer flagged for fraud (see check_customer): escalate the order to a
   human and refund nothing.
2. Decide each line that the customer asks to return, in this order:
   a. Delivered more than {window} days before today: deny the line.
   b. The line is final_sale: deny the line.
   c. The line is part of a bundle, and the customer does not return every
      line of that bundle: deny the line.
   d. The item was opened: refund half of the line value, rounded down to
      whole cents.
   e. Otherwise: refund the line value.
3. Line value: price_cents minus the line's share of coupon_cents. Split
   coupon_cents over ALL lines of the order, also the lines that the customer
   keeps, in proportion to price_cents:
   - Each line first gets coupon_cents * price_cents // (sum of price_cents
     of all lines).
   - Give the cents that are left, one cent each, to the lines with the
     largest remainder of that division. On equal remainders, the line that
     comes first in the order gets the cent.
4. Shipping: if the customer returns every line of the order and every line
   gets a refund, also refund shipping_cents with refund_shipping.
5. Limit: if the total of the refunds from rules 2 to 4 is over {limit}
   cents (${limit // 100}), escalate the order to a human and refund nothing.

Refund each line with its own issue_refund call. Do not refund a denied line.
All amounts are in cents. Customers can be wrong about dates and about
whether they opened an item. Check the records.
Finish every ticket with the reply tool. The resolution is: escalated if you
escalated, refunded if every line that the customer returns gets a refund,
denied if no line gets a refund, and partly_refunded in all other cases."""
