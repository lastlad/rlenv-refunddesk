"""For tests only: the tool calls of a correct agent, made from the answer key."""
from evals.agent import ToolCall
from evals.baselines import refund_calls
from refund_desk_v2_env.server.tasks import Task


def correct_calls(task: Task) -> list[ToolCall]:
    outcome, oid = task.outcome, task.order_id
    calls = [ToolCall("list_orders", {"customer": task.customer})]
    if outcome.escalate:
        calls.append(ToolCall("escalate", {"order_id": oid}))
    calls += refund_calls(oid, outcome, has_payment="payment" in task.orders[oid])
    calls.append(ToolCall("reply", {"resolution": outcome.resolution, "message": "done"}))
    return calls
