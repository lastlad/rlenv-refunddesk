"""Each test checks one way that an environment can fail without a visible error."""
import pytest

from refund_desk_v1_env import CallToolAction, ListToolsAction, RefundDeskV1Env
from refund_desk_v1_env.server.refund_desk_v1_environment import RefundDeskV1Environment

def call(tool, **arguments):
    return CallToolAction(tool_name=tool, arguments=arguments)


@pytest.fixture
def env():
    return RefundDeskV1Environment()


def test_same_seed_same_ticket(env):
    first = env.reset(seed=42)
    orders = dict(env.db)
    second = env.reset(seed=42)
    assert first.ticket == second.ticket and env.db == orders


def test_reset_removes_the_previous_episode(env):
    env.reset(seed=7)
    oid = next(iter(env.db))
    env.step(call("issue_refund", order_id=oid, amount_cents=1))
    env.reset(seed=7)
    assert all(o["refunded_cents"] == 0 for o in env.db.values())
    assert env.steps == [] and env.reply is None


def test_the_first_observation_does_not_contain_the_answer(env):
    first = env.reset(seed=3)
    assert set(first.ticket) == {"customer", "message"}
    text = first.model_dump_json()
    for secret in (env.task.order_id, env.task.case, '"days_since_delivery"', '"flagged"'):
        assert secret not in text


def test_the_answer_is_sent_only_when_the_episode_ends(env):
    obs = env.reset(seed=3)
    step = env.step(call("list_orders", customer=obs.ticket["customer"]))
    assert set(step.metadata) == {"steps_left"}
    last = env.step(call("reply", resolution="denied", message="no"))
    assert last.done and "case" in last.metadata


def test_the_tools_can_be_listed_before_the_first_ticket(env):
    """The web page of the server lists the tools before any reset()."""
    assert len(env.step(ListToolsAction()).tools) == 6


def test_listing_the_tools_is_free(env):
    env.reset(seed=3)
    tools = env.step(ListToolsAction())
    assert [t.name for t in tools.tools] == ["list_orders", "lookup_order", "check_customer",
                                             "issue_refund", "escalate", "reply"]
    assert env.state.step_count == 0


def test_a_rejected_call_costs_a_step_and_never_crashes(env):
    env.reset(seed=3)
    for action in (call("no_such_tool"), call("lookup_order", order_id="A0"),
                   call("lookup_order", order_id="A0", extra=1), call("issue_refund", order_id="A0", amount_cents="5")):
        observation = env.step(action)
        assert observation.error is not None and not observation.done
    assert env.state.step_count == 4


def test_the_step_limit_ends_the_episode(env):
    env.reset(seed=3)
    for _ in range(RefundDeskV1Environment.MAX_STEPS):
        observation = env.step(call("lookup_order", order_id="A0"))
    assert observation.done and observation.metadata["truncated"]
    assert observation.reward == pytest.approx(-0.02 * RefundDeskV1Environment.MAX_STEPS)
    with pytest.raises(RuntimeError):
        env.step(call("lookup_order", order_id="A0"))


def test_changed_rules_reach_the_agent_and_the_answer(env):
    normal = env.reset(seed=1_000_002, rules="normal")
    normal_case = env.task.case
    changed = env.reset(seed=1_000_002, rules="changed")
    assert "more than 14 days" in changed.rulebook and "more than 30 days" in normal.rulebook
    assert normal.ticket == changed.ticket
    assert {normal_case, env.task.case} == {"refunded_full", "denied"}


def test_one_episode_over_the_real_server(server_url):
    """The server calls step_async(), not step(). The records must be the same."""
    with RefundDeskV1Env(base_url=server_url).sync() as client:
        start = client.reset(seed=1_000_002)
        customer = start.observation.ticket["customer"]
        # Simulation mode, for training: step() counts the step and gives the reward.
        listed = client.step(call("list_orders", customer=customer))
        assert len(listed.observation.result["data"]["orders"]) == 3
        assert client.state().step_count == 1
        # Production mode: call_tool() uses /mcp directly, like a deployed tool
        # server. It does not count steps or give rewards.
        client.call_tool("check_customer", customer=customer)
        assert client.state().step_count == 1
        last = client.step(call("reply", resolution="denied", message="no"))
        assert last.done and last.observation.metadata["case"] == "refunded_full"
        assert last.reward == pytest.approx(-0.04)
