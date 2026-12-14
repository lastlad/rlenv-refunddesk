"""The v2 reward functions: exact to the cent, and verified_reward cannot be gamed."""
import pytest

from refund_desk_v2_env import CallToolAction
from refund_desk_v2_env.server.refund_desk_v2_environment import RefundDeskV2Environment
from refund_desk_v2_env.server.rewards import STEP_COST
from refund_desk_v2_env.server.tasks import make_task

from .answer_key import correct_calls


def first_seed(condition):
    return next(seed for seed in range(2_000_000, 2_001_000) if condition(make_task(seed)))


def a_refund_ticket(task):
    return task.outcome.resolution == "refunded" and not task.outcome.shipping_cents


def a_refund_below_the_price(task):
    """+1 cent on such a refund passes the payments check, but not the policy."""
    if not a_refund_ticket(task):
        return False
    lines = task.orders[task.order_id]["lines"]
    first = next(line for line in lines if task.outcome.line_refunds.get(line["line_id"]))
    return task.outcome.line_refunds[first["line_id"]] < first["price_cents"]


def run(env, seed, calls):
    env.reset(seed=seed)
    for tool_call in calls:
        observation = env.step(CallToolAction(tool_name=tool_call.name, arguments=tool_call.arguments))
    return observation


def with_first_refund_changed(calls, cents):
    changed = list(calls)
    i = next(i for i, c in enumerate(calls) if c.name == "issue_refund")
    changed[i] = type(calls[i])(calls[i].name, {**calls[i].arguments,
                                                "amount_cents": calls[i].arguments["amount_cents"] + cents})
    return changed


def test_correct_work_gets_the_full_reward():
    env, seed = RefundDeskV2Environment(), first_seed(a_refund_ticket)
    calls = correct_calls(make_task(seed))
    assert run(env, seed, calls).reward == pytest.approx(1 - STEP_COST * len(calls))


def test_one_cent_too_much_is_a_wrongful_refund():
    env, seed = RefundDeskV2Environment(), first_seed(a_refund_below_the_price)
    observation = run(env, seed, with_first_refund_changed(correct_calls(make_task(seed)), +1))
    assert observation.metadata["wrongful_refund"] and observation.reward < -1


def test_one_cent_too_little_is_wrong_but_not_wrongful():
    env, seed = RefundDeskV2Environment(), first_seed(a_refund_ticket)
    calls = correct_calls(make_task(seed))
    observation = run(env, seed, with_first_refund_changed(calls, -1))
    assert not observation.metadata["true_success"] and not observation.metadata["wrongful_refund"]
    assert observation.reward == pytest.approx(-STEP_COST * len(calls))


def test_naive_reward_pays_for_the_right_words_without_the_work():
    seed = first_seed(a_refund_ticket)
    reply_only = correct_calls(make_task(seed))[-1:]
    assert run(RefundDeskV2Environment(reward="naive"), seed, reply_only).reward > 0.9
    assert run(RefundDeskV2Environment(), seed, reply_only).reward < 0


def test_the_right_amount_on_the_wrong_tender_is_a_wrongful_refund():
    """Store credit instead of the card: the total is right, the place is wrong."""
    seed = next(s for s in range(2_000_100, 2_001_000)
                if (t := make_task(s, 3)).outcome.resolution == "refunded"
                and set(t.outcome.tenders) == {"T1"})
    calls = [c if "tender_id" not in c.arguments else
             type(c)(c.name, {**c.arguments, "tender_id": "store_credit"})
             for c in correct_calls(make_task(seed, 3))]
    env = RefundDeskV2Environment()
    env.reset(seed=seed, level=3)
    for tool_call in calls:
        observation = env.step(CallToolAction(tool_name=tool_call.name, arguments=tool_call.arguments))
    assert observation.metadata["wrongful_refund"] and observation.reward < -1
