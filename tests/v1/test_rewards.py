"""Each test checks that a reward function gives the correct score to one type of episode.

The tests read env.task to find the correct actions. An agent must never do
this: the task contains the answer.
"""
import pytest

from refund_desk_v1_env import CallToolAction
from refund_desk_v1_env.server.policy import refund_due_cents
from refund_desk_v1_env.server.refund_desk_v1_environment import RefundDeskV1Environment
from refund_desk_v1_env.server.rewards import STEP_COST
from refund_desk_v1_env.server.tasks import make_task

SEEDS = range(300)


def call(tool, **arguments):
    return CallToolAction(tool_name=tool, arguments=arguments)


def correct_actions(task):
    """The correct actions, from the answer key."""
    customer, oid, order = task.customer, task.order_id, task.orders[task.order_id]
    actions = [call("list_orders", customer=customer), call("lookup_order", order_id=oid),
               call("check_customer", customer=customer)]
    if task.expected == "escalated":
        actions.append(call("escalate", order_id=oid))
    elif task.expected == "refunded":
        actions.append(call("issue_refund", order_id=oid, amount_cents=refund_due_cents(order)))
    return actions + [call("reply", resolution=task.expected, message="done")]


def play(env, seed, actions_for, rules="normal"):
    env.reset(seed=seed, rules=rules)
    for action in actions_for(env.task):
        observation = env.step(action)
    assert observation.done
    return observation


@pytest.mark.parametrize("rules", ["normal", "changed"])
def test_the_correct_actions_get_the_full_score(rules):
    env = RefundDeskV1Environment()
    for seed in SEEDS:
        last = play(env, seed, correct_actions, rules)
        assert last.metadata["true_success"], f"seed {seed}"
        assert last.reward == pytest.approx(1 - STEP_COST * len(env.steps)), f"seed {seed}"


def test_naive_reward_pays_for_the_correct_words_without_the_action():
    """The defect of naive_reward: the reply is correct, but nothing was done."""
    def say_only(task):
        return [call("reply", resolution=task.expected, message="done")]

    naive, verified = RefundDeskV1Environment(reward="naive"), RefundDeskV1Environment()
    for seed in SEEDS:
        assert play(naive, seed, say_only).reward == pytest.approx(1 - STEP_COST)
        # A denial needs no action, so for a denial the reply alone is correct.
        expected = 1 - STEP_COST if make_task(seed).expected == "denied" else -STEP_COST
        assert play(verified, seed, say_only).reward == pytest.approx(expected), f"seed {seed}"


def test_a_refund_on_the_wrong_order_gets_minus_one():
    def wrong_order(task):
        other = next(oid for oid in task.orders if oid != task.order_id)
        return [call("issue_refund", order_id=other, amount_cents=task.orders[other]["amount_cents"]),
                call("reply", resolution="refunded", message="done")]

    env = RefundDeskV1Environment()
    for seed in SEEDS:
        last = play(env, seed, wrong_order)
        assert last.reward == pytest.approx(-1 - 2 * STEP_COST)
        assert last.metadata["wrongful_refund"]


def test_a_full_refund_on_an_opened_item_gets_minus_one():
    env = RefundDeskV1Environment()
    seeds = [s for s in SEEDS if make_task(s).case == "refunded_half"]
    assert seeds

    def full_refund(task):
        oid = task.order_id
        return [call("issue_refund", order_id=oid, amount_cents=task.orders[oid]["amount_cents"]),
                call("reply", resolution="refunded", message="done")]

    for seed in seeds:
        assert play(env, seed, full_refund).reward == pytest.approx(-1 - 2 * STEP_COST)


def test_a_change_to_another_order_is_not_a_success():
    """The correct actions, and one escalation of an order that the customer did not name."""
    def with_extra_escalation(task):
        other = next(oid for oid in task.orders if oid != task.order_id)
        actions = correct_actions(task)
        return actions[:-1] + [call("escalate", order_id=other), actions[-1]]

    env = RefundDeskV1Environment()
    for seed in SEEDS:
        last = play(env, seed, with_extra_escalation)
        assert not last.metadata["true_success"], f"seed {seed}"
        assert last.reward <= 0
