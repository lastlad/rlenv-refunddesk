"""The v2 environment: tools, steps, the end of an episode, and the server."""
import pytest

from refund_desk_v2_env import CallToolAction, ListToolsAction, RefundDeskV2Env
from refund_desk_v2_env.server.refund_desk_v2_environment import RefundDeskV2Environment

from .answer_key import correct_calls

SEED = 2_000_001
TOOLS = {"list_orders", "lookup_order", "check_customer", "issue_refund", "refund_shipping",
         "escalate", "reply"}


@pytest.fixture
def env():
    return RefundDeskV2Environment()


def call(tool, **arguments):
    return CallToolAction(tool_name=tool, arguments=arguments)


def test_the_tools_can_be_listed_before_reset(env):
    assert {tool.name for tool in env.step(ListToolsAction()).tools} == TOOLS


def test_the_rulebook_gives_the_date_of_today(env):
    start = env.reset(seed=SEED)
    assert f"Today is {env.task.today}." in start.rulebook
    assert start.ticket == {"customer": env.task.customer, "message": env.task.message}


@pytest.mark.parametrize("amount", ["12", 0, -5, 10**9])
def test_a_bad_refund_amount_is_rejected_and_costs_a_step(env, amount):
    env.reset(seed=SEED)
    line = env.task.orders[env.task.order_id]["lines"][0]
    observation = env.step(call("issue_refund", order_id=env.task.order_id, line_id=line["line_id"],
                                amount_cents=amount))
    assert observation.error is not None
    assert env.db == env.task.orders and env.state.step_count == 1


def test_a_line_is_refunded_only_once(env):
    env.reset(seed=SEED)
    oid, line_id = env.task.order_id, env.task.orders[env.task.order_id]["lines"][0]["line_id"]
    assert env.step(call("issue_refund", order_id=oid, line_id=line_id, amount_cents=1)).error is None
    assert env.step(call("issue_refund", order_id=oid, line_id=line_id, amount_cents=1)).error is not None


def test_an_unknown_line_is_rejected(env):
    env.reset(seed=SEED)
    observation = env.step(call("issue_refund", order_id=env.task.order_id, line_id="L9", amount_cents=1))
    assert "no line" in observation.error.message


def test_the_answer_is_sent_only_at_the_end(env):
    env.reset(seed=SEED)
    calls = correct_calls(env.task)
    for tool_call in calls[:-1]:
        observation = env.step(call(tool_call.name, **tool_call.arguments))
        assert not observation.done and "expected" not in observation.metadata
    observation = env.step(call(calls[-1].name, **calls[-1].arguments))
    assert observation.done and observation.metadata["true_success"]
    assert observation.metadata["level"] == 1 and observation.metadata["traps"] == env.task.traps


def test_the_step_limit_ends_the_episode(env):
    env.reset(seed=SEED)
    for _ in range(RefundDeskV2Environment.MAX_STEPS):
        observation = env.step(call("check_customer", customer=env.task.customer))
    assert observation.done and observation.metadata["truncated"]
    assert observation.reward == pytest.approx(-0.01 * RefundDeskV2Environment.MAX_STEPS)
    with pytest.raises(RuntimeError):
        env.step(call("check_customer", customer=env.task.customer))


def test_one_episode_over_the_real_server(server_url_v2):
    """The server calls step_async(), not step(). The records must be the same."""
    with RefundDeskV2Env(base_url=server_url_v2).sync() as client:
        start = client.reset(seed=SEED, level=1)
        customer = start.observation.ticket["customer"]
        listed = client.step(call("list_orders", customer=customer))
        assert all("items" in o for o in listed.observation.result["data"]["orders"])
        assert client.state().step_count == 1 and client.state().level == 1
