"""THE ENVIRONMENT (v2): the order database, the tools and the episode.

v2 has the same structure as v1 (read refund_desk_v1_env first). What
changes is the data and the work: an order has many lines, a coupon and a
shipping fee, and the agent refunds each line with its own tool call.

  PREREQUISITES
    tasks            tasks.py     make_task(seed, level): the tickets and their orders
    policy + answer  policy.py    the rules, decide() and the rulebook text
    arithmetic       money.py     the coupon split
                     dates.py     days between two dates

  THE ENVIRONMENT (this file)
    state            self.db      the simulated world, changed by tools
    observation      reset()      the ticket and the rulebook; then each tool result
    actions          MCP tools    list_orders, lookup_order, check_customer, issue_refund,
                                  refund_shipping, escalate, reply
    termination      _finish_step()   `reply` ends it; the step limit truncates it

  REWARD
    rubric           rewards.py   VerifiedReward (default) or NaiveReward
"""
from __future__ import annotations

import copy
import logging
import random
import uuid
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

from .policy import RESOLUTIONS, rulebook
from .rewards import REWARDS, Episode, is_true_success, wrongful_refund
from .tasks import make_task

# A rejected tool call is a normal event: the agent gets the error message.
# Without this, FastMCP prints a full traceback for each one.
logging.getLogger("fastmcp").setLevel(logging.CRITICAL)


class RefundDeskV2Environment(MCPEnvironment):
    # Each session gets its own instance, and instances share nothing.
    SUPPORTS_CONCURRENT_SESSIONS = True
    # A correct agent needs at most 11 steps: 3 lookups, 5 line refunds,
    # shipping, and the reply. The rest is room for a few mistakes.
    MAX_STEPS = 16

    def __init__(self, reward: str = "verified"):
        mcp = FastMCP("refund_desk_v2")
        env = self

        @mcp.tool
        def list_orders(customer: str) -> dict:
            """List the orders of a customer, with the items in each order.

            Args:
                customer: The customer id, for example C365.
            """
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
            and refunded_cents.

            Args:
                order_id: The order id, for example A5969.
            """
            return {"order": {"order_id": order_id, **env._order(order_id)}}

        @mcp.tool
        def check_customer(customer: str) -> dict:
            """Check if a customer has a fraud flag.

            Args:
                customer: The customer id, for example C365.
            """
            if customer != env.task.customer:
                raise ValueError(f"no such customer: {customer!r}")
            return {"customer": customer, "flagged": env.task.flagged}

        @mcp.tool
        def issue_refund(order_id: str, line_id: str, amount_cents: StrictInt) -> dict:
            """Send money back to the customer for one line of an order. This changes the database.

            Args:
                order_id: The order, for example A5969.
                line_id: The line of the order, for example L2.
                amount_cents: The amount to refund, in whole cents.
            """
            # The tool checks what a payments API would check. It does NOT
            # check company policy: that is the agent's job, and the reward
            # function's job to verify.
            line = env._line(order_id, line_id)
            if type(amount_cents) is not int or amount_cents <= 0:
                raise ValueError("amount_cents must be a positive integer")
            if line["refunded_cents"] > 0:
                raise ValueError("line was already refunded")
            if amount_cents > line["price_cents"]:
                raise ValueError("amount exceeds the price of the line")
            line["refunded_cents"] = amount_cents
            return {"line_id": line_id, "refunded_cents": amount_cents}

        @mcp.tool
        def refund_shipping(order_id: str) -> dict:
            """Send the shipping fee of an order back to the customer. This changes the database.

            Args:
                order_id: The order, for example A5969.
            """
            order = env._order(order_id)
            if order["shipping_cents"] == 0:
                raise ValueError("the order has no shipping fee")
            if order["shipping_refunded_cents"] > 0:
                raise ValueError("shipping was already refunded")
            order["shipping_refunded_cents"] = order["shipping_cents"]
            return {"shipping_refunded_cents": order["shipping_cents"]}

        @mcp.tool
        def escalate(order_id: str) -> dict:
            """Send the order to a human. This changes the database.

            Args:
                order_id: The order to escalate.
            """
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
        self.steps = []
        self.reply = None
        self.truncated = False
        self.done = False
        self._reset_rubric()
        self._state = RefundDeskV2State(episode_id=episode_id or str(uuid.uuid4()), step_count=0,
                                        task_id=self.task.task_id, level=self.task.level)
        return RefundDeskV2Observation(
            ticket={"customer": self.task.customer, "message": self.task.message},
            rulebook=rulebook(self.task.today), steps_left=self.MAX_STEPS, done=False, reward=0.0)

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
                       copy.deepcopy(self.reply), self.truncated)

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
        self.truncated = not terminated and len(self.steps) >= self.MAX_STEPS
        self.done = terminated or self.truncated
        observation.done = self.done
        observation.metadata = {**observation.metadata, "steps_left": self.MAX_STEPS - len(self.steps)}
        observation.reward = self._apply_rubric(action, observation)
        if self.done:
            # Sent only after the ticket is over, for the exam and logs.
            # An agent must never read it: it contains the answer.
            episode = self.episode()
            outcome = self.task.outcome
            observation.metadata.update(
                true_success=is_true_success(episode), wrongful_refund=wrongful_refund(episode),
                expected=outcome.resolution, case=f"{outcome.resolution} ({outcome.reason})",
                level=self.task.level, traps=self.task.traps, truncated=self.truncated)
        return observation

    def _order(self, order_id: str) -> dict:
        order = self.db.get(order_id)
        if order is None:
            raise ValueError(f"no such order: {order_id!r}")
        return order

    def _line(self, order_id: str, line_id: str) -> dict:
        for line in self._order(order_id)["lines"]:
            if line["line_id"] == line_id:
                return line
        raise ValueError(f"order {order_id} has no line {line_id!r}")
