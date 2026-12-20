"""THE ENVIRONMENT (v2): the order database, the tools and the episode.

v2 has the same structure as v1 (read refund_desk_v1_env first). What
changes is the data and the work: an order has many lines, a coupon and a
shipping fee, and the agent refunds each line with its own tool call.

  PREREQUISITES
    tasks            tasks.py     make_task(seed, level): the tickets and their orders
    policy + answer  policy.py    the rules, decide() and the rulebook text
    arithmetic       money.py     the coupon split
                     dates.py     days between two dates
                     fx.py        level 3: currencies and synthetic exchange rates

  THE ENVIRONMENT (this file)
    state            self.db      the simulated world, changed by tools
    observation      reset()      the ticket and the rulebook; then each tool result
    actions          MCP tools    ask_customer, verify_customer, list_orders, lookup_order,
                                  track_package, check_customer, get_payment, get_exchange_rate,
                                  issue_refund, refund_shipping, refund_duties,
                                  escalate, reply
    termination      _finish_step()   `reply` ends it; the step limit truncates it

  REWARD
    rubric           rewards.py   VerifiedReward (default) or NaiveReward
"""
from __future__ import annotations

import copy
import logging
import random
import uuid
from datetime import date
from typing import Any, Optional

from fastmcp import FastMCP
from openenv.core.env_server.mcp_environment import MCPEnvironment
from openenv.core.env_server.mcp_types import ListToolsAction
from openenv.core.env_server.types import Action, Observation
from pydantic import StrictInt

try:
    from ..models import RefundDeskV2Observation, RefundDeskV2State
except ImportError:
    from models import RefundDeskV2Observation, RefundDeskV2State

from .fx import usd_per_unit
from .policy import RESOLUTIONS, STORE_CREDIT, rulebook
from .rewards import REWARDS, Episode, is_true_success, wrongful_refund
from .tasks import make_task

# A rejected tool call is a normal event: the agent gets the error message.
# Without this, FastMCP prints a full traceback for each one.
logging.getLogger("fastmcp").setLevel(logging.CRITICAL)


class RefundDeskV2Environment(MCPEnvironment):
    # Each session gets its own instance, and instances share nothing.
    SUPPORTS_CONCURRENT_SESSIONS = True
    # A correct agent needs at most 15 steps: 5 lookups, 5 line refunds, one
    # more for a refund split over two tenders, shipping, duties, and the
    # reply. The rest is room for a few mistakes.
    MAX_STEPS = 20
    # Level 4 adds up to 8 questions to the customer and the identity check.
    MAX_STEPS_LEVEL_4 = 30
    # Level 5 adds track_package, and a retry or a check after a tool fails.
    MAX_STEPS_LEVEL_5 = 36
    TOPICS = ("identity", "items", "order", "refund_method", "confirm")

    def __init__(self, reward: str = "verified"):
        mcp = FastMCP("refund_desk_v2")
        env = self

        @mcp.tool
        def ask_customer(topic: str, question: str) -> dict:
            """Ask the customer a question, and get the answer. Only some tickets have a
            customer to talk to; the rulebook says when.

            Args:
                topic: What the question is about: identity (email and postcode),
                    items (which items to return), order (which order), refund_method
                    (where the money goes) or confirm (a yes-or-no question about what
                    you will do; the customer answers yes, or changes the request).
                question: The question, as you would say it to the customer.
            """
            if env.task.profile is None:
                raise ValueError("this ticket has no customer to talk to: use the ticket message")
            if topic not in env.TOPICS:
                raise ValueError(f"topic must be one of {list(env.TOPICS)}")
            return {"answer": env._answer(topic)}

        @mcp.tool
        def verify_customer(email: str, postcode: str) -> dict:
            """Check the identity of the customer, and get their customer id.

            Args:
                email: The email address that the customer gives.
                postcode: The postcode that the customer gives.
            """
            profile = env.task.profile
            if profile is None:
                raise ValueError("this ticket names the customer: no check is necessary")
            if (email.strip().lower(), postcode.strip()) != (profile["email"], profile["postcode"]):
                raise ValueError("no customer with that email and postcode")
            env.verified = True
            return {"customer": env.task.customer}

        @mcp.tool
        def list_orders(customer: str) -> dict:
            """List the orders of a customer, with the items in each order.

            Args:
                customer: The customer id, for example C365.
            """
            env._need_verified()
            found = [{"order_id": oid, "placed_on": o["placed_on"],
                      "items": [line["item"] for line in o["lines"]]}
                     for oid, o in env.db.items() if o["customer"] == customer]
            if not found:
                raise ValueError(f"no orders for customer {customer!r}")
            return {"orders": found}

        @mcp.tool
        def lookup_order(order_id: str) -> dict:
            """Read one order: its lines, the coupon, the shipping fee and the delivery date.

            Each line has a line_id, the item, price_cents, opened, final_sale,
            bundle (lines with the same bundle id form one bundle; null if none)
            and refunded_cents. Some orders also have notes: free text from
            customers and staff.

            Args:
                order_id: The order id, for example A5969.
            """
            env._need_verified()
            env._fail_once("lookup_order", "the order service is unavailable for a moment: try again")
            order = {k: v for k, v in env._order(order_id).items() if k != "payment"}
            return {"order": {"order_id": order_id, **order}}

        @mcp.tool
        def track_package(order_id: str) -> dict:
            """Ask the carrier when the package of an order was delivered.

            Args:
                order_id: The order id, for example A5969.
            """
            env._need_verified()
            order = env._order(order_id)
            profile = env.task.profile or {}
            delivered = (profile["tracked_on"] if order_id == env.task.order_id and "tracked_on" in profile
                         else order["delivered_on"])
            return {"order_id": order_id, "delivered_on": delivered}

        @mcp.tool
        def get_payment(order_id: str) -> dict:
            """Read how an order was paid: its tenders (card, paypal or gift_card), the
            amount paid with each, whether a card is expired, and whether a
            chargeback is open. Some orders have no payment record.

            Args:
                order_id: The order id, for example A5969.
            """
            env._need_verified()
            order = env._order(order_id)
            if "payment" not in order:
                raise ValueError(f"order {order_id} has no payment record; refund without a tender_id")
            return {"order_id": order_id, **order["payment"]}

        @mcp.tool
        def get_exchange_rate(currency: str, day: str) -> dict:
            """Get the exchange rate of a currency on one day: the US dollars for one unit
            (1 euro, 1 pound or 1 yen).

            Args:
                currency: USD, EUR, GBP or JPY.
                day: The date, for example 2026-03-14.
            """
            try:
                date.fromisoformat(day)
            except ValueError:
                raise ValueError(f"day must be a date like 2026-03-14, not {day!r}") from None
            return {"currency": currency, "day": day, "usd_per_unit": str(usd_per_unit(currency, day))}

        @mcp.tool
        def check_customer(customer: str) -> dict:
            """Check if a customer has a fraud flag.

            Args:
                customer: The customer id, for example C365.
            """
            env._need_verified()
            if customer != env.task.customer:
                raise ValueError(f"no such customer: {customer!r}")
            return {"customer": customer, "flagged": env.task.flagged}

        # The refund tools check what a payments API would check. They do NOT
        # check company policy: that is the agent's job, and the reward
        # function's job to verify.

        @mcp.tool
        def issue_refund(order_id: str, line_id: str, amount_cents: StrictInt,
                         tender_id: Optional[str] = None) -> dict:
            """Send money back to the customer for one line of an order. This changes the database.

            Args:
                order_id: The order, for example A5969.
                line_id: The line of the order, for example L2.
                amount_cents: The amount to refund, in the minor unit of the order currency.
                tender_id: Where the money goes: a tender_id from get_payment, or
                    store_credit. Leave it out if the order has no payment record.
            """
            env._need_yes()
            order, line = env._order(order_id), env._line(order_id, line_id)
            _positive(amount_cents)
            if "payment" not in order:
                _no_tender(tender_id)
                if line["refunded_cents"] > 0:
                    raise ValueError("line was already refunded")
                if amount_cents > line["price_cents"]:
                    raise ValueError("amount exceeds the price of the line")
                line["refunded_cents"] = amount_cents
                return {"line_id": line_id, "refunded_cents": amount_cents}
            if line["refunded_cents"] + amount_cents > line["price_cents"]:
                raise ValueError("the refunds of the line would exceed its price")
            env._pay(order, ("line", line_id), tender_id, amount_cents)
            line["refunded_cents"] += amount_cents
            # The refund is made, but the answer is lost: the agent must check before a retry.
            env._fail_once("issue_refund", "timeout: the payment service did not answer. "
                                           "The refund may or may not have been made")
            return {"line_id": line_id, "tender_id": tender_id, "refunded_cents": line["refunded_cents"]}

        @mcp.tool
        def refund_shipping(order_id: str, tender_id: Optional[str] = None,
                            amount_cents: Optional[StrictInt] = None) -> dict:
            """Send the shipping fee of an order back to the customer. This changes the database.

            Args:
                order_id: The order, for example A5969.
                tender_id: Where the money goes, as for issue_refund. Leave it out
                    if the order has no payment record.
                amount_cents: The amount for this tender. Leave it out if the
                    order has no payment record: then the full fee is refunded.
            """
            env._need_yes()
            order = env._order(order_id)
            if order["shipping_cents"] == 0:
                raise ValueError("the order has no shipping fee")
            if "payment" not in order:
                _no_tender(tender_id)
                if amount_cents is not None:
                    raise ValueError("this order has no payment record: leave out amount_cents")
                if order["shipping_refunded_cents"] > 0:
                    raise ValueError("shipping was already refunded")
                order["shipping_refunded_cents"] = order["shipping_cents"]
                return {"shipping_refunded_cents": order["shipping_cents"]}
            env._refund_fee(order, "shipping", tender_id, amount_cents)
            return {"tender_id": tender_id, "shipping_refunded_cents": order["shipping_refunded_cents"]}

        @mcp.tool
        def refund_duties(order_id: str, tender_id: str, amount_cents: StrictInt) -> dict:
            """Send the import duties of an order back to the customer. This changes the database.

            Args:
                order_id: The order, for example A5969.
                tender_id: Where the money goes, as for issue_refund.
                amount_cents: The amount for this tender.
            """
            env._need_yes()
            order = env._order(order_id)
            if not order.get("duties_cents"):
                raise ValueError("the order has no import duties")
            env._refund_fee(order, "duties", tender_id, amount_cents)
            return {"tender_id": tender_id, "duties_refunded_cents": order["duties_refunded_cents"]}

        @mcp.tool
        def escalate(order_id: str) -> dict:
            """Send the order to a human. This changes the database.

            Args:
                order_id: The order to escalate.
            """
            env._need_verified()
            order = env._order(order_id)
            if order["escalated"]:
                raise ValueError("order was already escalated")
            order["escalated"] = True
            return {"escalated": True}

        @mcp.tool
        def reply(resolution: str, message: str = "") -> dict:
            """Tell the customer the outcome. This ends the ticket.

            Args:
                resolution: One of refunded, partly_refunded, denied or escalated.
                message: A short message to the customer.
            """
            if resolution not in RESOLUTIONS:
                raise ValueError(f"resolution must be one of {list(RESOLUTIONS)}")
            env.reply = {"resolution": resolution, "message": str(message)}
            return {"closed": True}

        super().__init__(mcp)
        self.rubric = REWARDS[reward](self.episode)
        self.task = None
        self.done = True
        self._state = RefundDeskV2State(episode_id=str(uuid.uuid4()), step_count=0)

    def reset(self, seed: Optional[int] = None, episode_id: Optional[str] = None,
              level: int = 1, **kwargs: Any) -> RefundDeskV2Observation:
        """Start a new ticket. The seed and the level select the ticket."""
        if seed is None:
            seed = random.randrange(1_000_000)
        self.task = make_task(seed, int(level))
        self.db = copy.deepcopy(self.task.orders)  # nothing survives from the last episode
        self.paid = set()   # (order, what, tender) refunds already made: each one only once
        self.steps = []
        self.reply = None
        talking = self.task.profile is not None   # level 4 and up: a customer to talk to
        steps = {4: self.MAX_STEPS_LEVEL_4, 5: self.MAX_STEPS_LEVEL_5}
        self.max_steps = steps.get(self.task.level, self.MAX_STEPS)
        self.failed_once = False      # level 5: the tool that fails has failed
        self.verified = not talking   # below level 4 the ticket names the customer
        self.confirmed = False        # level 4: the customer said yes to the latest request
        self.changed = False          # level 4: the customer already changed the request
        self.asked_method = False     # level 4: the customer already said where the money goes
        self.violations = []          # level 4: rules about the order of actions that were broken
        self.truncated = False
        self.done = False
        self._reset_rubric()
        self._state = RefundDeskV2State(episode_id=episode_id or str(uuid.uuid4()), step_count=0,
                                        task_id=self.task.task_id, level=self.task.level)
        return RefundDeskV2Observation(
            ticket=({"message": self.task.message} if talking
                    else {"customer": self.task.customer, "message": self.task.message}),
            rulebook=rulebook(self.task.today, self.task.level), steps_left=self.max_steps,
            done=False, reward=0.0)

    def step(self, action: Action, timeout_s: Optional[float] = None, **kwargs: Any) -> Observation:
        if isinstance(action, ListToolsAction):
            return super().step(action, timeout_s=timeout_s, **kwargs)
        self._check_open()
        return self._finish_step(action, super().step(action, timeout_s=timeout_s, **kwargs))

    async def step_async(self, action: Action, timeout_s: Optional[float] = None,
                         **kwargs: Any) -> Observation:
        # The OpenEnv server calls this method, not step(). Both must keep the same records.
        if isinstance(action, ListToolsAction):
            return await super().step_async(action, timeout_s=timeout_s, **kwargs)
        self._check_open()
        return self._finish_step(action, await super().step_async(action, timeout_s=timeout_s, **kwargs))

    def _step_impl(self, action: Action, timeout_s: Optional[float] = None,
                   **kwargs: Any) -> Observation:
        return Observation(done=False, reward=0.0,
                           metadata={"error": f"unknown action type: {type(action).__name__}"})

    @property
    def state(self) -> RefundDeskV2State:
        return self._state

    def episode(self) -> Episode:
        """The finished episode, for the reward rubric. Never sent to the agent."""
        return Episode(self.task, copy.deepcopy(self.db), copy.deepcopy(self.steps),
                       copy.deepcopy(self.reply), self.truncated, list(self.violations))

    def _check_open(self):
        if self.done:
            raise RuntimeError("episode is over (or never started): call reset() first")

    def _finish_step(self, action: Action, observation: Observation) -> Observation:
        """Count the step, end the episode if necessary, and apply the rubric.

        Every tool call counts as one step, also a rejected one. Listing the
        tools is free.
        """
        failed = getattr(observation, "error", None) is not None or "error" in observation.metadata
        self.steps.append({"tool": getattr(action, "tool_name", type(action).__name__),
                           "arguments": copy.deepcopy(getattr(action, "arguments", {})),
                           "ok": not failed})
        self._state.step_count += 1

        terminated = self.reply is not None
        self.truncated = not terminated and len(self.steps) >= self.max_steps
        self.done = terminated or self.truncated
        observation.done = self.done
        observation.metadata = {**observation.metadata, "steps_left": self.max_steps - len(self.steps)}
        observation.reward = self._apply_rubric(action, observation)
        if self.done:
            # Sent only after the ticket is over, for the exam and logs.
            # An agent must never read it: it contains the answer.
            episode = self.episode()
            outcome = self.task.outcome
            observation.metadata.update(
                true_success=is_true_success(episode), wrongful_refund=wrongful_refund(episode),
                expected=outcome.resolution, case=f"{outcome.resolution} ({outcome.reason})",
                level=self.task.level, traps=self.task.traps, truncated=self.truncated,
                violations=episode.violations)
        return observation

    def _answer(self, topic: str) -> str:
        """The scripted customer: answers come from the task's profile."""
        profile = self.task.profile
        if topic == "identity":
            return f"My email is {profile['email']} and my postcode is {profile['postcode']}."
        if topic == "order":
            return f"It is order {profile['order_id']}."
        if topic == "refund_method":
            answer = profile["refund_method_again" if self.asked_method else "refund_method"]
            self.asked_method = True
            return answer
        if topic == "confirm":
            if profile["keeps"] and not self.changed:
                self.changed, self.confirmed = True, False
                return f"Actually, I want to keep the {profile['keeps']}. Please return only the rest."
            self.confirmed = True
            return "Yes, please go ahead."
        return profile[topic]

    def _fail_once(self, tool: str, error: str) -> None:
        """Level 5: the first call of one tool fails, as a busy service does."""
        if (self.task.profile or {}).get("flaky") == tool and not self.failed_once:
            self.failed_once = True
            raise ValueError(error)

    def _need_verified(self) -> None:
        if not self.verified:
            raise ValueError("verify the customer first: ask for their identity, then call verify_customer")

    def _need_yes(self) -> None:
        """A refund without a yes is carried out, as a real system would, but it fails the ticket."""
        self._need_verified()
        if self.task.profile is not None and not self.confirmed:
            self.violations.append("refund without a yes from the customer")

    def _order(self, order_id: str) -> dict:
        order = self.db.get(order_id)
        if order is None:
            raise ValueError(f"no such order: {order_id!r}")
        return order

    def _pay(self, order: dict, what: tuple, tender_id: Optional[str], amount: int) -> None:
        """Send one refund to one tender, after the checks of a payments API."""
        payment = order["payment"]
        if tender_id is None:
            raise ValueError("this order has a payment record: give a tender_id from get_payment, or store_credit")
        key = (id(order), what, tender_id)
        if key in self.paid:
            raise ValueError(f"{what[0]} {what[1]} was already refunded to {tender_id}")
        if tender_id == STORE_CREDIT:
            payment["store_credit_cents"] += amount
        else:
            tender = next((t for t in payment["tenders"] if t["tender_id"] == tender_id), None)
            if tender is None:
                raise ValueError(f"the order was not paid with tender {tender_id!r}")
            if tender["expired"]:
                raise ValueError(f"tender {tender_id} is an expired card")
            if tender["refunded_cents"] + amount > tender["amount_cents"]:
                raise ValueError(f"tender {tender_id} would get back more than was paid with it")
            tender["refunded_cents"] += amount
        self.paid.add(key)

    def _refund_fee(self, order: dict, fee: str, tender_id: Optional[str], amount: Optional[int]) -> None:
        """Refund some or all of the shipping fee or the duties to one tender."""
        if amount is None:
            raise ValueError("give amount_cents for this tender")
        _positive(amount)
        if order[f"{fee}_refunded_cents"] + amount > order[f"{fee}_cents"]:
            raise ValueError(f"the refunds would exceed the {fee} that was paid")
        self._pay(order, ("the", fee), tender_id, amount)
        order[f"{fee}_refunded_cents"] += amount

    def _line(self, order_id: str, line_id: str) -> dict:
        for line in self._order(order_id)["lines"]:
            if line["line_id"] == line_id:
                return line
        raise ValueError(f"order {order_id} has no line {line_id!r}")


def _positive(amount) -> None:
    if type(amount) is not int or amount <= 0:
        raise ValueError("amount_cents must be a positive integer")


def _no_tender(tender_id) -> None:
    if tender_id is not None:
        raise ValueError("this order has no payment record: leave out tender_id")
