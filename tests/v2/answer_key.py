"""For tests only: the tool calls of a correct agent, made from the answer key."""
from evals.agent import ToolCall
from evals.baselines import refund_calls
from refund_desk_v2_env.server.tasks import Task


def correct_calls(task: Task) -> list[ToolCall]:
    outcome, oid, profile = task.outcome, task.order_id, task.profile
    calls = []
    if profile:   # level 4: verify the customer first
        calls += [ToolCall("ask_customer", {"topic": "identity", "question": "Who are you?"}),
                  ToolCall("verify_customer", {"email": profile["email"], "postcode": profile["postcode"]})]
    calls.append(ToolCall("list_orders", {"customer": task.customer}))
    if outcome.escalate:
        calls.append(ToolCall("escalate", {"order_id": oid}))
    refunds = refund_calls(oid, outcome, has_payment="payment" in task.orders[oid])
    if profile:
        # The customer who changes the request does so at the first confirmation.
        confirm = ToolCall("ask_customer", {"topic": "confirm", "question": "Is that OK?"})
        calls += [confirm] * (bool(profile["keeps"]) + bool(refunds))
    calls += refunds
    calls.append(ToolCall("reply", {"resolution": outcome.resolution, "message": "done"}))
    return calls
