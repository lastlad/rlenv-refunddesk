"""THE ENVIRONMENT: the order database, the tools and the episode, the OpenEnv way.

The environment is built on OpenEnv's `MCPEnvironment`. The six tools are
MCP tools: each one is a plain Python function, and FastMCP makes its schema
from the type hints and the docstring.
An agent calls a tool with `CallToolAction(tool_name=..., arguments=...)`.

The parts, and where they live:

  PREREQUISITES (synthetic in this demo; real data in a real project)
    tasks            tasks.py     make_task(seed): the tickets and their orders
    policy + answer  policy.py    the 5 rules, expected_case() and the rulebook text

  THE ENVIRONMENT (this file)
    state            self.db      the simulated world, mutated by tools
    observation      reset()      the ticket and the rulebook; then each tool result
    actions          MCP tools    list_orders, lookup_order, check_customer,
                                  issue_refund, escalate, reply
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
from pydantic import StrictInt
from openenv.core.env_server.mcp_environment import MCPEnvironment
from openenv.core.env_server.mcp_types import ListToolsAction
from openenv.core.env_server.types import Action, Observation

try:
    from ..models import RefundDeskV1Observation, RefundDeskV1State
except ImportError:
    from models import RefundDeskV1Observation, RefundDeskV1State

from .policy import CHANGED_RULES, RESOLUTIONS, RULES, rulebook
from .rewards import REWARDS, Episode, is_true_success, wrongful_refund
from .tasks import make_task

RULE_SETS = {"normal": RULES, "changed": CHANGED_RULES}

# A rejected tool call is a normal event: the agent gets the error message.
# Without this, FastMCP prints a full traceback for each one.
logging.getLogger("fastmcp").setLevel(logging.CRITICAL)


class RefundDeskV1Environment(MCPEnvironment):
    # Each session gets its own instance, and instances share nothing.
    SUPPORTS_CONCURRENT_SESSIONS = True
    MAX_STEPS = 8

    def __init__(self, reward: str = "verified"):
        mcp = FastMCP("refund_desk")
        env = self

        @mcp.tool
        def list_orders(customer: str) -> dict:
            """List the orders of a customer, to find the order for the item that they name.

            Args:
                customer: The customer id, for example C365.
            """
            found = [{"order_id": oid, "item": o["item"]}
                     for oid, o in env.db.items() if o["customer"] == customer]
            if not found:
                raise ValueError(f"no orders for customer {customer!r}")
            return {"orders": found}

        @mcp.tool
        def lookup_order(order_id: str) -> dict:
            """Read one order: the amount, the days since delivery, and if the item was opened.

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
        def issue_refund(order_id: str, amount_cents: StrictInt) -> dict:
            """Send money back to the customer. This changes the database.

            Args:
                order_id: The order to refund.
                amount_cents: The amount to refund, in whole cents.
            """
            # The tool checks what a payments API would check (amount, duplicates).
            # It does NOT check company policy. That is the agent's job, and the
            # reward function's job to verify.
            order = env._order(order_id)
            if type(amount_cents) is not int or amount_cents <= 0:
                raise ValueError("amount_cents must be a positive integer")
            if order["refunded_cents"] > 0:
                raise ValueError("order was already refunded")
            if amount_cents > order["amount_cents"]:
                raise ValueError("amount exceeds what was paid")
            order["refunded_cents"] = amount_cents
            return {"refunded_cents": amount_cents}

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
                resolution: One of refunded, denied or escalated.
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
        self._state = RefundDeskV1State(episode_id=str(uuid.uuid4()), step_count=0)

    def reset(self, seed: Optional[int] = None, episode_id: Optional[str] = None,
              rules: str = "normal", **kwargs: Any) -> RefundDeskV1Observation:
        """Start a new ticket. The seed selects the ticket. `rules` is "normal" or
        "changed" (14 days, 5000 cents)."""
        if seed is None:
            seed = random.randrange(1_000_000)
        policy = RULE_SETS[rules]
        self.task = make_task(seed, policy)
        self.db = copy.deepcopy(self.task.orders)  # nothing survives from the last episode
        self.steps = []
        self.reply = None
        self.truncated = False
        self.done = False
        self._reset_rubric()
        self._state = RefundDeskV1State(episode_id=episode_id or str(uuid.uuid4()), step_count=0,
                                      task_id=self.task.task_id, rules=rules)
        return RefundDeskV1Observation(
            ticket={"customer": self.task.customer, "message": self.task.message},
            rulebook=rulebook(policy), steps_left=self.MAX_STEPS, done=False, reward=0.0)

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
    def state(self) -> RefundDeskV1State:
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
            # Sent only after the ticket is over, for training and logs.
            # An agent must never read it: it contains the answer.
            episode = self.episode()
            observation.metadata.update(true_success=is_true_success(episode),
                                        wrongful_refund=wrongful_refund(episode),
                                        expected=self.task.expected, case=self.task.case,
                                        truncated=self.truncated)
        return observation

    def _order(self, order_id: str) -> dict:
        order = self.db.get(order_id)
        if order is None:
            raise ValueError(f"no such order: {order_id!r}")
        return order
