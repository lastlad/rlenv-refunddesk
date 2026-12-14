"""For tests only: the tool calls of a correct agent, made from the answer key."""
from evals.agent import ToolCall
from refund_desk_v2_env.server.tasks import Task


def correct_calls(task: Task) -> list[ToolCall]:
    outcome, oid = task.outcome, task.order_id
    calls = [ToolCall("list_orders", {"customer": task.customer})]
    if outcome.escalate:
        calls.append(ToolCall("escalate", {"order_id": oid}))
    calls += [ToolCall("issue_refund", {"order_id": oid, "line_id": line_id, "amount_cents": cents})
              for line_id, cents in outcome.line_refunds.items() if cents]
    if outcome.shipping_cents:
        calls.append(ToolCall("refund_shipping", {"order_id": oid}))
    calls.append(ToolCall("reply", {"resolution": outcome.resolution, "message": "done"}))
    return calls
