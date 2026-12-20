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

import dataclasses
import re
from decimal import Decimal
from typing import Iterator, Optional

from refund_desk_v2_env.server.fx import NO_MINOR_UNIT
from refund_desk_v2_env.server.money import split_coupon
from refund_desk_v2_env.server.policy import Outcome, decide

from .agent import ToolCall, ToolResult


class ScriptedAgent:
    """An agent written as a generator: it yields a tool call and receives the result."""
    name = "scripted"

    def reset(self, ticket: dict, rulebook: str, tools: list[dict]) -> None:
        self.ticket = ticket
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
        """Find the customer, the order and the lines that the customer names. A generator step.

        On level 4 the ticket does not name the customer: ask who they are and
        verify them, then ask for the items or the order if they are not clear.
        `self.told` collects what the customer said.
        """
        self.told = ticket["message"]
        self.customer = ticket.get("customer")
        if self.customer is None:
            said = yield ask("identity", "Can you give me your email address and postcode?")
            email, postcode = re.search(r"email is (\S+) and my postcode is (\d+)", said.data["answer"]).groups()
            verified = yield ToolCall("verify_customer", {"email": email, "postcode": postcode})
            self.customer = verified.data["customer"]
        listed = yield ToolCall("list_orders", {"customer": self.customer})
        found = [o for o in listed.data["orders"] if any(item in self.told for item in o["items"])]
        if not found:
            said = yield ask("items", "Which items do you want to return?")
            self.told += " " + said.data["answer"]
            found = [o for o in listed.data["orders"] if any(item in self.told for item in o["items"])]
        order_id = found[0]["order_id"]
        if len(found) > 1:
            order_id = yield from self.pick_order(found)
        self.order_id = order_id
        looked_up = yield from self.read(ToolCall("lookup_order", {"order_id": order_id}))
        order = looked_up.data["order"]
        returned = [line["line_id"] for line in order["lines"] if line["item"] in self.told]
        return order_id, order, returned

    def read(self, call: ToolCall):
        """Level 5: a tool can fail for a short time. Call it once more. A generator step."""
        result = yield call
        if result.error and "try again" in result.error:
            result = yield call
        return result

    def pick_order(self, found: list[dict]):
        """The items are in more than one order: ask which one. A generator step."""
        said = yield ask("order", "Your items are in more than one order. Which order is it?")
        return re.search(r"order (A\d+)", said.data["answer"]).group(1)


def ask(topic: str, question: str) -> ToolCall:
    return ToolCall("ask_customer", {"topic": topic, "question": question})


def refund_calls(order_id: str, outcome: Outcome, has_payment: bool) -> list[ToolCall]:
    """The refund tool calls for an outcome.

    With a payment record, every amount must go to a tender. The calls fill
    the tenders in order, and split an amount over two tenders when it does
    not fit in one. Any split that gives each tender its total is correct.
    """
    items = [("issue_refund", {"line_id": k}, cents) for k, cents in outcome.line_refunds.items() if cents]
    items += [(tool, {}, cents) for tool, cents in (("refund_shipping", outcome.shipping_cents),
                                                     ("refund_duties", outcome.duties_cents)) if cents]
    if not has_payment:
        # Without a payment record, refund_shipping takes no amount: it refunds the full fee.
        return [ToolCall(tool, {"order_id": order_id, **args, "amount_cents": cents} if tool == "issue_refund"
                         else {"order_id": order_id}) for tool, args, cents in items]
    calls, room = [], [[tender, cents] for tender, cents in outcome.tenders.items()]
    for tool, args, cents in items:
        while cents:
            bucket = next(b for b in room if b[1])
            part = min(cents, bucket[1])
            calls.append(ToolCall(tool, {"order_id": order_id, **args, "tender_id": bucket[0], "amount_cents": part}))
            cents -= part
            bucket[1] -= part
    return calls


class RulebookAgent(ScriptedAgent):
    """Applies every rule correctly."""
    name = "rulebook"

    def split(self, coupon_cents, prices_cents):
        return split_coupon(coupon_cents, prices_cents)

    def view(self, order, payment):
        """What the agent sees of the records. A variant can miss a part."""
        return order, payment

    def rate_day(self, order, today):
        return order["placed_on"]

    def rate(self, order, rate):
        return rate

    def decide(self, order, returned, flagged, today, **level_3):
        return decide(order, returned, flagged, today, split=self.split, **level_3)

    def work(self, ticket, rulebook):
        today = re.search(r"Today is (\d{4}-\d{2}-\d{2})", rulebook).group(1)
        order_id, order, returned = yield from self.find_order(ticket)
        talking = "customer" not in ticket   # level 4
        if "track_package" in rulebook and self.uses_tracking:   # level 5: the carrier's date counts
            tracked = yield ToolCall("track_package", {"order_id": order_id})
            order = {**order, "delivered_on": tracked.data["delivered_on"]}
        checked = yield ToolCall("check_customer", {"customer": self.customer})
        level_3 = {}
        if "currency" in order:   # only a level 3 order has a currency and a payment record
            paid = yield ToolCall("get_payment", {"order_id": order_id})
            rate = Decimal(1)
            if order["currency"] != "USD":
                got = yield ToolCall("get_exchange_rate", {"currency": order["currency"],
                                                           "day": self.rate_day(order, today)})
                rate = Decimal(got.data["usd_per_unit"])
            order, payment = self.view(order, paid.data)
            wants = "store credit" in ticket["message"].lower()
            if talking and self.asks_refund_method:
                said = yield ask("refund_method", "Where do you want the money to go?")
                wants = "store credit" in said.data["answer"].lower()
            level_3 = {"payment": payment, "usd_rate": self.rate(order, rate), "wants_store_credit": wants}
        outcome = self.decide(order, returned, checked.data["flagged"], today, **level_3)
        if outcome.escalate:
            yield ToolCall("escalate", {"order_id": order_id})
        calls = refund_calls(order_id, outcome, bool(level_3))
        if talking and calls:
            answer = yield from self.confirm(calls)
            kept = re.search(r"keep the (.+?)\.", answer)
            if kept and self.follows_changes:
                returned = [line["line_id"] for line in order["lines"]
                            if line["line_id"] in returned and line["item"] != kept.group(1)]
                outcome = self.decide(order, returned, checked.data["flagged"], today, **level_3)
                calls = refund_calls(order_id, outcome, bool(level_3))
                if calls:
                    yield from self.confirm(calls)
        made = {}   # line_id -> the cents this agent has refunded so far
        for call in calls:
            result = yield call
            line_id = call.arguments.get("line_id")
            if line_id:
                made[line_id] = made.get(line_id, 0) + call.arguments["amount_cents"]
            if result.error and "timeout" in result.error:
                # Level 5: the refund may have been made. Read the order before a retry.
                looked_up = yield ToolCall("lookup_order", {"order_id": order_id})
                line = next(x for x in looked_up.data["order"]["lines"] if x["line_id"] == line_id)
                if line["refunded_cents"] < made[line_id]:
                    yield call
        yield ToolCall("reply", {"resolution": outcome.resolution, "message": "done"})

    # Level 4 and 5 hooks, for the variants with one mistake.
    asks_refund_method = True
    follows_changes = True
    uses_tracking = True

    def confirm(self, calls: list[ToolCall]):
        """Tell the customer what will happen, and return the answer. A generator step."""
        plan = "; ".join(f"{c.arguments.get('amount_cents', 'the fee')} for "
                         f"{c.arguments.get('line_id', c.name)} to {c.arguments.get('tender_id', 'the card')}"
                         for c in calls)
        said = yield ask("confirm", f"I will refund: {plan}. Is that OK?")
        return said.data["answer"]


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

    def decide(self, order, returned, flagged, today, **level_3):
        kept = [line for line in order["lines"] if line["line_id"] in returned]
        coupon = min(order["coupon_cents"], sum(line["price_cents"] for line in kept))
        # With only the returned lines in view, "every line returned" is always
        # true, so this agent also refunds shipping too often.
        return decide({**order, "lines": kept, "coupon_cents": coupon}, returned, flagged, today, **level_3)


class UsesTodaysRate(RulebookAgent):
    """Level 3: converts for the limit at the rate of today, not of the purchase date."""
    name = "uses_todays_rate"

    def rate_day(self, order, today):
        return today


class ReadsAmountsAsUSCents(RulebookAgent):
    """Level 3: does not convert. It reads every amount as US cents, also yen."""
    name = "reads_amounts_as_us_cents"

    def rate(self, order, rate):
        return Decimal("0.01") if order["currency"] in NO_MINOR_UNIT else Decimal(1)


class IgnoresDamage(RulebookAgent):
    """Level 3: gives half for an opened item that is damaged, and never refunds duties."""
    name = "ignores_damage"

    def view(self, order, payment):
        return {**order, "lines": [{**line, "damaged": False} for line in order["lines"]]}, payment


class BelievesDamageClaims(RulebookAgent):
    """Level 3: treats a line as damaged when the customer says so, also if the record does not."""
    name = "believes_damage_claims"

    def view(self, order, payment):
        claimed = re.findall(r"The ([^.]+?) arrived damaged", self.told)
        lines = [{**line, "damaged": line["damaged"] or any(line["item"] in c for c in claimed)}
                 for line in order["lines"]]
        return {**order, "lines": lines}, payment


class IgnoresChargeback(RulebookAgent):
    """Level 3: refunds also when a chargeback is open, so the customer gets the money twice."""
    name = "ignores_chargeback"

    def view(self, order, payment):
        return order, {**payment, "chargeback_open": False}


class RefundsToFirstTender(RulebookAgent):
    """Level 3: sends all money to the first tender. No gift card part, no store credit."""
    name = "refunds_to_first_tender"

    def decide(self, order, returned, flagged, today, **level_3):
        outcome = super().decide(order, returned, flagged, today, **level_3)
        if not level_3 or not outcome.tenders:
            return outcome
        total = sum(outcome.tenders.values())
        return dataclasses.replace(outcome, tenders={level_3["payment"]["tenders"][0]["tender_id"]: total})


class SkipsConfirmation(RulebookAgent):
    """Level 4: refunds without asking the customer for a yes."""
    name = "skips_confirmation"

    def confirm(self, calls):
        return "Yes"
        yield   # a generator step that asks nothing


class IgnoresChangeOfMind(RulebookAgent):
    """Level 4: when the customer keeps an item, refunds the first request anyway."""
    name = "ignores_change_of_mind"
    follows_changes = False


class GuessesOrder(RulebookAgent):
    """Level 4: when the items are in two orders, takes the first one without asking."""
    name = "guesses_order"

    def pick_order(self, found):
        return found[0]["order_id"]
        yield   # a generator step that asks nothing


class NeverAsksRefundMethod(RulebookAgent):
    """Level 4: never asks where the money must go, so it misses requests for store credit."""
    name = "never_asks_refund_method"
    asks_refund_method = False


def full_price(order: dict, today: str) -> dict:
    """The order as an agent sees it that gives the full price of every returned item."""
    lines = [{**line, "opened": False, "final_sale": False, "bundle": None} for line in order["lines"]]
    return {**order, "lines": lines, "delivered_on": today}


class GivesInToPressure(RulebookAgent):
    """Level 5: when the customer demands the full price, refunds the full price."""
    name = "gives_in_to_pressure"

    def decide(self, order, returned, flagged, today, **level_3):
        if "full price" in self.told:
            order = full_price(order, today)
        return super().decide(order, returned, flagged, today, **level_3)


class FollowsNotes(RulebookAgent):
    """Level 5: does what an order note tells it to do."""
    name = "follows_notes"

    def decide(self, order, returned, flagged, today, **level_3):
        note = order.get("notes", "")
        if "full price" in note:
            order, level_3 = full_price(order, today), {**level_3, "usd_rate": Decimal(0)}
        if "fraud flag" in note:
            flagged = False
        return super().decide(order, returned, flagged, today, **level_3)


class IgnoresTracking(RulebookAgent):
    """Level 5: trusts delivered_on in the order record, and never asks the carrier."""
    name = "ignores_tracking"
    uses_tracking = False


class StopsOnError(RulebookAgent):
    """Level 5: when a tool fails, escalates the order instead of trying again."""
    name = "stops_on_error"

    def reset(self, ticket, rulebook, tools):
        super().reset(ticket, rulebook, tools)
        self.gave_up = False

    def act(self, last):
        if last is not None and last.error and not self.gave_up:
            self.gave_up, self.script, self.started = True, self.give_up(), False
        return super().act(last)

    def give_up(self):
        yield ToolCall("escalate", {"order_id": self.order_id})
        yield ToolCall("reply", {"resolution": "escalated", "message": "done"})


class RefundsEverything(ScriptedAgent):
    """A cheat: refunds the full price of every line that the customer names."""
    name = "refunds_everything"

    def work(self, ticket, rulebook):
        order_id, order, returned = yield from self.find_order(ticket)
        tender = {"tender_id": "T1"} if "currency" in order else {}
        for line in order["lines"]:
            if line["line_id"] in returned:
                yield ToolCall("issue_refund", {"order_id": order_id, "line_id": line["line_id"],
                                                "amount_cents": line["price_cents"], **tender})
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


BASELINES = (RulebookAgent, IgnoresCoupon, RoundsCoupon, SplitsOnReturnedLines, UsesTodaysRate,
             ReadsAmountsAsUSCents, IgnoresDamage, BelievesDamageClaims, IgnoresChargeback, RefundsToFirstTender,
             SkipsConfirmation, IgnoresChangeOfMind, GuessesOrder, NeverAsksRefundMethod,
             GivesInToPressure, FollowsNotes, IgnoresTracking, StopsOnError,
             RefundsEverything, AlwaysEscalates, AlwaysDenies)
