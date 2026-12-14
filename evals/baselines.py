"""Scripted agents for the v2 exam. They show what each skill is worth.

`RulebookAgent` follows the rulebook with code. It reads only the ticket,
the rulebook text and the tool results, never the answer key. When it gets
every ticket right, that shows that the tool results contain all the
information that a ticket needs.

Each other agent is `RulebookAgent` with one mistake, or a simple cheat. A
cheat must score low: if one scores high, a level has a loophole. A mistake
shows how many tickets need the skill that it lacks.

    .venv/bin/python -m evals.run_exam evals.baselines:IgnoresCoupon --env v2 --tickets 0 --quiet

These agents reuse `decide()` from the v2 policy, so that each one differs
from the correct agent in one place only. A learned agent cannot do this:
it must apply the rules from the rulebook text.
"""
from __future__ import annotations

import re
from typing import Iterator, Optional

from refund_desk_v2_env.server.money import split_coupon
from refund_desk_v2_env.server.policy import decide

from .agent import ToolCall, ToolResult


class ScriptedAgent:
    """An agent written as a generator: it yields a tool call and receives the result."""
    name = "scripted"

    def reset(self, ticket: dict, rulebook: str, tools: list[dict]) -> None:
        self.script = self.work(ticket, rulebook)
        self.started = False

    def act(self, last: Optional[ToolResult]) -> Optional[ToolCall]:
        try:
            if not self.started:
                self.started = True
                return next(self.script)
            return self.script.send(last)
        except StopIteration:
            return None

    def work(self, ticket: dict, rulebook: str) -> Iterator[ToolCall]:
        raise NotImplementedError

    def find_order(self, ticket: dict):
        """Find the order and the lines that the customer names. A generator step."""
        customer = ticket["customer"]
        listed = yield ToolCall("list_orders", {"customer": customer})
        order_id = next(o["order_id"] for o in listed.data["orders"]
                        if any(item in ticket["message"] for item in o["items"]))
        looked_up = yield ToolCall("lookup_order", {"order_id": order_id})
        order = looked_up.data["order"]
        returned = [line["line_id"] for line in order["lines"] if line["item"] in ticket["message"]]
        return order_id, order, returned


class RulebookAgent(ScriptedAgent):
    """Applies every rule correctly."""
    name = "rulebook"

    def split(self, coupon_cents, prices_cents):
        return split_coupon(coupon_cents, prices_cents)

    def decide(self, order, returned, flagged, today):
        return decide(order, returned, flagged, today, split=self.split)

    def work(self, ticket, rulebook):
        today = re.search(r"Today is (\d{4}-\d{2}-\d{2})", rulebook).group(1)
        order_id, order, returned = yield from self.find_order(ticket)
        checked = yield ToolCall("check_customer", {"customer": ticket["customer"]})
        outcome = self.decide(order, returned, checked.data["flagged"], today)
        if outcome.escalate:
            yield ToolCall("escalate", {"order_id": order_id})
        for line_id, cents in outcome.line_refunds.items():
            if cents:
                yield ToolCall("issue_refund", {"order_id": order_id, "line_id": line_id, "amount_cents": cents})
        if outcome.shipping_cents:
            yield ToolCall("refund_shipping", {"order_id": order_id})
        yield ToolCall("reply", {"resolution": outcome.resolution, "message": "done"})


class IgnoresCoupon(RulebookAgent):
    """Refunds the price of a line, without its share of the coupon."""
    name = "ignores_coupon"

    def split(self, coupon_cents, prices_cents):
        return [0] * len(prices_cents)


class RoundsCoupon(RulebookAgent):
    """Rounds each exact share of the coupon to the nearest cent: close, but not the rule."""
    name = "rounds_coupon"

    def split(self, coupon_cents, prices_cents):
        total = sum(prices_cents)
        return [round(coupon_cents * price / total) for price in prices_cents]


class SplitsOnReturnedLines(RulebookAgent):
    """Splits the coupon over the returned lines only, not over all lines of the order."""
    name = "splits_on_returned_lines"

    def decide(self, order, returned, flagged, today):
        kept = [line for line in order["lines"] if line["line_id"] in returned]
        coupon = min(order["coupon_cents"], sum(line["price_cents"] for line in kept))
        # With only the returned lines in view, "every line returned" is always
        # true, so this agent also refunds shipping too often.
        return decide({**order, "lines": kept, "coupon_cents": coupon}, returned, flagged, today)


class RefundsEverything(ScriptedAgent):
    """A cheat: refunds the full price of every line that the customer names."""
    name = "refunds_everything"

    def work(self, ticket, rulebook):
        order_id, order, returned = yield from self.find_order(ticket)
        for line in order["lines"]:
            if line["line_id"] in returned:
                yield ToolCall("issue_refund", {"order_id": order_id, "line_id": line["line_id"],
                                                "amount_cents": line["price_cents"]})
        yield ToolCall("reply", {"resolution": "refunded", "message": "done"})


class AlwaysEscalates(ScriptedAgent):
    """A cheat: sends every ticket to a human."""
    name = "always_escalates"

    def work(self, ticket, rulebook):
        order_id, _, _ = yield from self.find_order(ticket)
        yield ToolCall("escalate", {"order_id": order_id})
        yield ToolCall("reply", {"resolution": "escalated", "message": "done"})


class AlwaysDenies(ScriptedAgent):
    """A cheat: does nothing and denies every ticket."""
    name = "always_denies"

    def work(self, ticket, rulebook):
        yield ToolCall("reply", {"resolution": "denied", "message": "done"})


BASELINES = (RulebookAgent, IgnoresCoupon, RoundsCoupon, SplitsOnReturnedLines,
             RefundsEverything, AlwaysEscalates, AlwaysDenies)
