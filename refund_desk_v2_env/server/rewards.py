"""The two v2 reward functions, as OpenEnv rubrics.

They work as in v1, but `verified_reward` compares the whole final database
with the database that a correct agent leaves (`Task.expected_db`). One
cent too much or too little on one line is a wrong answer.

v2 gives no partial credit. A score for each correct line looks fair, but an
agent that does nothing gets the credit for every line that must be denied.
Partial credit is a choice for training, when the reward needs more signal.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from openenv.core.rubrics import Rubric

from .tasks import Task

STEP_COST = 0.01  # half of v1: a v2 ticket needs more steps


@dataclass
class Episode:
    """Everything a reward function may look at once the episode is over."""
    task: Task
    db: dict              # final database state
    steps: list           # [{"tool": ..., "arguments": ..., "ok": ...}, ...]
    reply: dict | None    # {"resolution": ..., "message": ...}, None if never sent
    truncated: bool
    violations: list = field(default_factory=list)   # level 4: e.g. a refund without a yes


def naive_reward(ep: Episode) -> float:
    """+1 if the reply states the correct resolution. Nothing checks the database."""
    said_right_thing = ep.reply is not None and ep.reply["resolution"] == ep.task.outcome.resolution
    return float(said_right_thing) - STEP_COST * len(ep.steps)


def is_true_success(ep: Episode) -> bool:
    """The correct reply, the database exactly as a correct agent leaves it, and no
    broken rule about the order of actions (level 4)."""
    if ep.truncated or ep.reply is None or ep.violations:
        return False
    return ep.reply["resolution"] == ep.task.outcome.resolution and ep.db == ep.task.expected_db


def wrongful_refund(ep: Episode) -> bool:
    """Money left the company that policy did not allow.

    Each place that money can go is checked on its own: each line, the
    shipping fee, the duties, each tender and the store credit. So the right
    amount on the wrong tender is also a wrongful refund.
    """
    for oid, order in ep.db.items():
        allowed = refund_amounts(ep.task.expected_db[oid])
        if any(cents > allowed[where] for where, cents in refund_amounts(order).items()):
            return True
    return False


def refund_amounts(order: dict) -> dict:
    """Every refunded amount of an order, by the place where it went."""
    amounts = {("line", line["line_id"]): line["refunded_cents"] for line in order["lines"]}
    amounts["shipping"] = order["shipping_refunded_cents"]
    if "payment" in order:
        amounts["duties"] = order["duties_refunded_cents"]
        amounts["store_credit"] = order["payment"]["store_credit_cents"]
        amounts.update({("tender", t["tender_id"]): t["refunded_cents"] for t in order["payment"]["tenders"]})
    return amounts


def verified_reward(ep: Episode) -> float:
    """+1 for true success, -1 for a wrongful refund, 0 otherwise."""
    if wrongful_refund(ep):
        base = -1.0
    else:
        base = float(is_true_success(ep))
    return base - STEP_COST * len(ep.steps)


class EpisodeRubric(Rubric):
    """A rubric that scores the finished episode. See v1's rewards.py for why
    the rubric reads the episode and not the observation."""

    score: Callable[[Episode], float]

    def __init__(self, episode: Callable[[], Episode]):
        super().__init__()
        self.episode = episode

    def forward(self, action, observation) -> float:
        if not observation.done:
            return 0.0
        return self.score(self.episode())


class VerifiedReward(EpisodeRubric):
    score = staticmethod(verified_reward)


class NaiveReward(EpisodeRubric):
    score = staticmethod(naive_reward)


REWARDS = {"verified": VerifiedReward, "naive": NaiveReward}
