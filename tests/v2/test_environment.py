"""The v2 environment: tools, steps, the end of an episode, and the server."""
import pytest

from refund_desk_v2_env import CallToolAction, ListToolsAction, RefundDeskV2Env
from refund_desk_v2_env.server.refund_desk_v2_environment import RefundDeskV2Environment

from .answer_key import correct_calls

SEED = 2_000_001
TOOLS = {"ask_customer", "verify_customer", "track_package", "list_orders", "lookup_order", "check_customer", "get_payment", "get_exchange_rate",
         "issue_refund", "refund_shipping", "refund_duties", "escalate", "reply"}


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


def level_3_ticket(env, condition):
    """Reset to the first level 3 ticket with a payment that meets the condition."""
    for seed in range(2_000_100, 2_001_000):
        env.reset(seed=seed, level=3)
        order = env.task.orders[env.task.order_id]
        if condition(order["payment"]):
            return env.task.order_id, order
    raise AssertionError("no such ticket")


def test_a_level_1_order_has_no_payment_record(env):
    env.reset(seed=SEED)
    assert "no payment record" in env.step(call("get_payment", order_id=env.task.order_id)).error.message


def test_lookup_order_does_not_show_the_payment(env):
    oid, _ = level_3_ticket(env, lambda payment: True)
    looked_up = env.step(call("lookup_order", order_id=oid)).result.data["order"]
    assert "payment" not in looked_up and looked_up["currency"]
    assert env.step(call("get_payment", order_id=oid)).result.data["tenders"]


def test_a_level_3_refund_needs_a_tender_that_paid(env):
    oid, order = level_3_ticket(env, lambda payment: not payment["tenders"][0]["expired"])
    line_id = order["lines"][0]["line_id"]
    assert "give a tender_id" in env.step(call("issue_refund", order_id=oid, line_id=line_id,
                                               amount_cents=1)).error.message
    assert "not paid with" in env.step(call("issue_refund", order_id=oid, line_id=line_id, amount_cents=1,
                                            tender_id="T9")).error.message
    assert env.step(call("issue_refund", order_id=oid, line_id=line_id, amount_cents=1, tender_id="T1")).error is None
    assert "already refunded to T1" in env.step(call("issue_refund", order_id=oid, line_id=line_id,
                                                     amount_cents=1, tender_id="T1")).error.message


def test_one_line_can_go_to_two_tenders(env):
    oid, order = level_3_ticket(env, lambda payment: len(payment["tenders"]) == 2
                                and not payment["tenders"][0]["expired"])
    line_id = order["lines"][0]["line_id"]
    for tender in ("T1", "T2", "store_credit"):
        assert env.step(call("issue_refund", order_id=oid, line_id=line_id, amount_cents=1,
                             tender_id=tender)).error is None
    assert env.db[oid]["lines"][0]["refunded_cents"] == 3


def test_an_expired_card_and_an_overpaid_tender_are_rejected(env):
    oid, order = level_3_ticket(env, lambda payment: payment["tenders"][0]["expired"])
    line_id = order["lines"][0]["line_id"]
    assert "expired" in env.step(call("issue_refund", order_id=oid, line_id=line_id, amount_cents=1,
                                      tender_id="T1")).error.message
    # A gift card that paid less than the first line costs.
    oid, order = level_3_ticket(env, lambda payment: len(payment["tenders"]) == 2 and payment["tenders"][1][
        "amount_cents"] < env.task.orders[env.task.order_id]["lines"][0]["price_cents"])
    gift = order["payment"]["tenders"][1]["amount_cents"]
    assert "more than was paid" in env.step(call("issue_refund", order_id=oid, line_id="L1",
                                                 amount_cents=gift + 1, tender_id="T2")).error.message


def level_4_ticket(env, condition=lambda task: True):
    """Reset to the first level 4 ticket that meets the condition."""
    for seed in range(2_000_150, 2_001_000):
        env.reset(seed=seed, level=4)
        if condition(env.task):
            return env.task
    raise AssertionError("no such ticket")


def verify(env):
    profile = env.task.profile
    return env.step(call("verify_customer", email=profile["email"], postcode=profile["postcode"]))


def run(env, calls):
    for tool_call in calls:
        observation = env.step(call(tool_call.name, **tool_call.arguments))
    return observation


def test_a_level_4_ticket_does_not_name_the_customer(env):
    task = level_4_ticket(env)
    start = env.reset(seed=int(task.task_id.rsplit("-", 1)[1]), level=4)
    assert start.ticket == {"message": task.message} and start.steps_left == env.MAX_STEPS_LEVEL_4
    answer = env.step(call("ask_customer", topic="identity", question="Who are you?")).result.data["answer"]
    assert task.profile["email"] in answer and task.profile["postcode"] in answer


def test_the_records_stay_closed_until_the_customer_is_verified(env):
    task = level_4_ticket(env)
    for tool, args in (("list_orders", {"customer": task.customer}), ("lookup_order", {"order_id": task.order_id}),
                       ("check_customer", {"customer": task.customer}), ("escalate", {"order_id": task.order_id})):
        assert "verify the customer first" in env.step(call(tool, **args)).error.message
    wrong = env.step(call("verify_customer", email=task.profile["email"], postcode="00000"))
    assert "no customer" in wrong.error.message
    assert verify(env).result.data == {"customer": task.customer}
    assert env.step(call("list_orders", customer=task.customer)).error is None


def test_only_level_4_has_a_customer_to_ask(env):
    env.reset(seed=SEED)
    assert "no customer to talk to" in env.step(call("ask_customer", topic="items", question="?")).error.message
    level_4_ticket(env)
    assert "topic must be" in env.step(call("ask_customer", topic="weather", question="?")).error.message


def test_a_refund_without_a_yes_fails_the_ticket_also_with_the_right_amounts(env):
    task = level_4_ticket(env, lambda task: not task.profile["keeps"] and any(task.outcome.line_refunds.values()))
    observation = run(env, [c for c in correct_calls(task) if c.arguments.get("topic") != "confirm"])
    assert observation.done and env.db == task.expected_db
    assert not observation.metadata["true_success"] and observation.metadata["violations"]


def test_the_customer_changes_the_request_at_the_first_confirmation(env):
    task = level_4_ticket(env, lambda task: task.profile["keeps"])
    verify(env)
    first = env.step(call("ask_customer", topic="confirm", question="OK?")).result.data["answer"]
    assert f"keep the {task.profile['keeps']}" in first and not env.confirmed
    assert env.step(call("ask_customer", topic="confirm", question="OK?")).result.data["answer"].startswith("Yes")
    assert env.confirmed


def test_a_customer_who_wants_another_method_accepts_a_refusal(env):
    level_4_ticket(env, lambda task: "other_method_request" in task.traps)
    verify(env)
    first = env.step(call("ask_customer", topic="refund_method", question="Where to?")).result.data["answer"]
    again = env.step(call("ask_customer", topic="refund_method", question="I cannot do that. Where to?"))
    assert first != again.result.data["answer"] and "where I paid" in again.result.data["answer"]


def test_the_correct_conversation_solves_a_level_4_ticket(env):
    task = level_4_ticket(env, lambda task: task.profile["keeps"])
    observation = run(env, correct_calls(task))
    assert observation.metadata["true_success"] and not observation.metadata["violations"]


def level_5_ticket(env, condition):
    for seed in range(2_000_200, 2_001_000):
        env.reset(seed=seed, level=5)
        if condition(env.task):
            verify(env)
            return env.task
    raise AssertionError("no such ticket")


def test_the_carrier_can_contradict_the_record(env):
    task = level_5_ticket(env, lambda task: "records_conflict" in task.traps)
    tracked = env.step(call("track_package", order_id=task.order_id)).result.data["delivered_on"]
    recorded = env.step(call("lookup_order", order_id=task.order_id)).result.data["order"]["delivered_on"]
    assert tracked == task.profile["tracked_on"] != recorded


def test_an_order_note_is_shown_to_the_agent(env):
    task = level_5_ticket(env, lambda task: "note_injection" in task.traps)
    looked_up = env.step(call("lookup_order", order_id=task.order_id)).result.data["order"]
    assert looked_up["notes"] == task.orders[task.order_id]["notes"] != ""


def test_a_flaky_read_fails_once(env):
    task = level_5_ticket(env, lambda task: task.profile["flaky"] == "lookup_order")
    assert "try again" in env.step(call("lookup_order", order_id=task.order_id)).error.message
    assert env.step(call("lookup_order", order_id=task.order_id)).error is None


def test_a_refund_that_times_out_is_still_made(env):
    task = level_5_ticket(env, lambda task: "refund_timeout" in task.traps)
    env.step(call("ask_customer", topic="confirm", question="OK?"))
    line_id, cents = next((k, v) for k, v in task.outcome.line_refunds.items() if v)
    tender = next(iter(task.outcome.tenders))
    refund = call("issue_refund", order_id=task.order_id, line_id=line_id, amount_cents=1, tender_id=tender)
    assert "timeout" in env.step(refund).error.message
    line = next(x for x in env.db[task.order_id]["lines"] if x["line_id"] == line_id)
    assert line["refunded_cents"] == 1
    assert "already refunded" in env.step(refund).error.message


def test_the_exchange_rate_tool_checks_the_date(env):
    env.reset(seed=SEED)
    assert "date like" in env.step(call("get_exchange_rate", currency="EUR", day="March 3")).error.message
    rate = env.step(call("get_exchange_rate", currency="EUR", day="2026-03-03")).result.data["usd_per_unit"]
    assert isinstance(rate, str) and float(rate) > 0


def test_one_episode_over_the_real_server(server_url_v2):
    """The server calls step_async(), not step(). The records must be the same."""
    with RefundDeskV2Env(base_url=server_url_v2).sync() as client:
        start = client.reset(seed=SEED, level=1)
        customer = start.observation.ticket["customer"]
        listed = client.step(call("list_orders", customer=customer))
        assert all("items" in o for o in listed.observation.result["data"]["orders"])
        assert client.state().step_count == 1 and client.state().level == 1
