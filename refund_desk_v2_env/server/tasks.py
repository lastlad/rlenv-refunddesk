"""PREREQUISITE: the v2 tasks (the tickets and their order data).

One seed and one level give one ticket, always the same. Level 1 makes
orders with 2 to 5 lines, coupons, shipping fees, bundles and final-sale
lines. The customer returns some or all of the lines of one order.

`traps` lists the parts of a ticket where an agent can make a mistake. The
exam counts the score for each trap, which shows which skills a model lacks.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

from .dates import days_before
from .policy import LEVELS, Outcome, decide, final_database

ITEMS = (
    "headphones", "kettle", "backpack", "desk lamp", "keyboard", "phone case", "water bottle",
    "yoga mat", "toaster", "monitor stand", "webcam", "hair dryer", "blender", "rain jacket",
    "running shoes", "coffee grinder", "bath towel set", "phone charger", "bike light",
    "travel mug", "mouse pad", "notebook set", "picture frame", "wall clock", "pillow",
)
CLAIMS = (
    "It only arrived last week.",
    "I've had them for a while now.",
    "I never even opened anything.",
    "Everything is still in the original packaging.",
    "",
)
SHIPPING_FEES = (0, 3_99, 5_99, 8_49)


@dataclass(frozen=True)
class Task:
    task_id: str
    level: int
    today: str
    customer: str
    flagged: bool
    order_id: str           # the order that the ticket is about
    returned: list          # the line ids that the customer returns
    message: str
    orders: dict            # the initial database; the environment works on a copy
    outcome: Outcome        # the answer. Never shown to the agent.
    expected_db: dict       # the database after a correct agent. Never shown either.
    traps: list = field(default_factory=list)


def make_task(seed: int, level: int = 1) -> Task:
    """Same seed and level -> same task, always. Uses its own RNG, never the global one."""
    if level not in LEVELS:
        raise ValueError(f"level must be one of {list(LEVELS)}")
    rng = random.Random(seed)
    today = (date(2026, 1, 1) + timedelta(days=rng.randrange(365))).isoformat()
    customer = f"C{rng.randint(100, 999)}"
    flagged = rng.random() < 0.1
    names = iter(rng.sample(ITEMS, 15))    # unique names, so a named item is one line only
    ids = sorted(f"A{n}" for n in rng.sample(range(1000, 9999), rng.randint(2, 3)))
    order_id = rng.choice(ids)

    orders = {}
    for oid in ids:
        if oid == order_id:
            orders[oid] = _ticket_order(rng, customer, today, names)
        else:
            orders[oid] = _other_order(rng, customer, today, names)
    returned = _returned_lines(rng, orders[order_id]["lines"])

    items = [line["item"] for line in orders[order_id]["lines"] if line["line_id"] in returned]
    message = f"I want to return the {_join(items)} from my order. {rng.choice(CLAIMS)}".strip()
    outcome = decide(orders[order_id], returned, flagged, today)
    return Task(f"refund-v2-{level}-{seed}", level, today, customer, flagged, order_id, returned,
                message, orders, outcome, final_database(orders, order_id, outcome),
                _traps(orders[order_id], returned, outcome))


def _line(line_id, item, price_cents, opened=False, final_sale=False, bundle=None):
    return {"line_id": line_id, "item": item, "price_cents": price_cents, "opened": opened,
            "final_sale": final_sale, "bundle": bundle, "refunded_cents": 0}


def _order(customer, today, days_since_delivery, lines, coupon_cents, shipping_cents):
    delivered = days_before(today, days_since_delivery)
    return {"customer": customer, "placed_on": days_before(delivered, 3), "delivered_on": delivered,
            "lines": lines, "coupon_cents": coupon_cents, "shipping_cents": shipping_cents,
            "shipping_refunded_cents": 0, "escalated": False}


def _ticket_order(rng, customer, today, names):
    n = rng.randint(2, 5)
    lines = [_line(f"L{i + 1}", next(names), rng.randint(4_00, 70_00), opened=rng.random() < 0.35,
                   final_sale=rng.random() < 0.12) for i in range(n)]
    if rng.random() < 0.4:
        for line in rng.sample(lines, 2):
            line["bundle"] = "B1"
    total = sum(line["price_cents"] for line in lines)
    # Odd coupon amounts, so the split of the coupon almost always has remainders.
    coupon = rng.randint(2_00, min(25_00, total // 3)) if rng.random() < 0.6 else 0
    days = rng.randint(2, 25) if rng.random() < 0.85 else rng.randint(40, 90)
    return _order(customer, today, days, lines, coupon, rng.choice(SHIPPING_FEES))


def _other_order(rng, customer, today, names):
    """Another order of the same customer. Its lines are refundable, so an agent
    that acts on the wrong order moves real (simulated) money."""
    lines = [_line(f"L{i + 1}", next(names), rng.randint(4_00, 45_00)) for i in range(rng.randint(1, 3))]
    return _order(customer, today, rng.randint(2, 25), lines, 0, rng.choice(SHIPPING_FEES))


def _returned_lines(rng, lines):
    ids = [line["line_id"] for line in lines]
    if rng.random() < 0.4:
        return ids
    returned = rng.sample(ids, rng.randint(1, len(ids) - 1))
    # Half of the time, a customer who returns one line of a bundle returns all of it.
    bundle = [line["line_id"] for line in lines if line["bundle"]]
    if bundle and set(bundle) & set(returned) and rng.random() < 0.5:
        returned = sorted(set(returned) | set(bundle))
    return sorted(returned)


def _join(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" and {items[-1]}"


def _traps(order, returned, outcome):
    reasons = set(outcome.line_reasons.values())
    traps = {"flagged", "over_limit"} & {outcome.reason}
    traps |= reasons & {"outside_window", "final_sale", "partial_bundle", "half"}
    if order["coupon_cents"] and outcome.reason != "flagged" and reasons & {"full", "half"}:
        traps.add("coupon")
    if any(line["bundle"] and line["line_id"] in returned for line in order["lines"]) \
            and "partial_bundle" not in reasons:
        traps.add("whole_bundle")
    if len(returned) == len(order["lines"]) and order["shipping_cents"]:
        traps.add("shipping")
    return sorted(traps)
