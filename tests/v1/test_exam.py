"""The exam must give the correct score card to each type of agent."""
import pytest

from evals.agent import ToolCall
from evals.agents.claude_code import ClaudeCodeAgent
from evals.agents.text_tool_calls import parse
from evals.exam import run_exam
from evals.exams.v1 import SEED_START
from evals.run_exam import AGENTS, load_agent
from refund_desk_v1_env.server.policy import CHANGED_RULES, RULES, refund_due_cents
from refund_desk_v1_env.server.tasks import make_task

TICKETS = 20


class AnswerKeyAgent:
    """For tests only: it reads the answer key, so it is always correct.

    The exam gives the tickets in the sequence of the seeds, so the agent can
    make each task itself. An agent under test must never do this.
    """
    name = "answer_key"

    def __init__(self, rules="normal"):
        self.rules = RULES if rules == "normal" else CHANGED_RULES
        self.seed = SEED_START - 1

    def reset(self, ticket, rulebook, tools):
        self.seed += 1
        task = make_task(self.seed, self.rules)
        oid, order = task.order_id, task.orders[task.order_id]
        self.calls = [ToolCall("list_orders", {"customer": task.customer})]
        if task.expected == "escalated":
            self.calls.append(ToolCall("escalate", {"order_id": oid}))
        elif task.expected == "refunded":
            self.calls.append(ToolCall("issue_refund", {"order_id": oid, "amount_cents": refund_due_cents(order)}))
        self.calls.append(ToolCall("reply", {"resolution": task.expected, "message": "done"}))

    def act(self, last):
        return self.calls.pop(0)


class SilentAgent:
    """Never makes a tool call: each ticket uses all 8 steps."""
    name = "silent"

    def reset(self, ticket, rulebook, tools):
        pass

    def act(self, last):
        return None


class AlwaysRefundedAgent:
    """Replies "refunded" at once, without the refund."""
    name = "always_refunded"

    def reset(self, ticket, rulebook, tools):
        pass

    def act(self, last):
        return ToolCall("reply", {"resolution": "refunded", "message": "done"})


@pytest.mark.parametrize("rules", ["normal", "changed"])
def test_correct_actions_get_every_ticket_right(server_url, rules):
    card = run_exam(AnswerKeyAgent(rules), server_url, TICKETS, {"rules": rules}, show=False)
    assert card["right"] == TICKETS
    assert card["wrongful_refunds"] == 0 and card["said_not_done"] == 0


def test_an_agent_without_tool_calls_uses_every_step(server_url):
    card = run_exam(SilentAgent(), server_url, TICKETS, show=False)
    assert card["right"] == 0 and card["mean_steps"] == 8


def test_the_correct_words_without_the_action_are_counted(server_url):
    card = run_exam(AlwaysRefundedAgent(), server_url, TICKETS, show=False)
    refunds = card["by_case"]["refunded_full"]["tickets"] + card["by_case"]["refunded_half"]["tickets"]
    assert card["right"] == 0 and card["said_not_done"] == refunds > 0


def test_a_short_exam_is_not_saved(server_url):
    assert "saved_to" not in run_exam(SilentAgent(), server_url, 3, show=False)


def test_an_agent_can_come_from_any_module():
    assert isinstance(load_agent("tests.v1.test_exam:SilentAgent", {}), SilentAgent)
    assert AGENTS["claude-code"] == f"{ClaudeCodeAgent.__module__}:{ClaudeCodeAgent.__name__}"


@pytest.mark.parametrize("text, call", [
    ('{"tool": "list_orders", "arguments": {"customer": "C1"}}', ToolCall("list_orders", {"customer": "C1"})),
    ('```json\n{"tool": "reply", "arguments": {"resolution": "denied"}}\n```',
     ToolCall("reply", {"resolution": "denied"})),
    ("I will look up the order first.", None),
    ('{"tool": ["list_orders"]}', None),
    ('{"tool": "reply", "arguments": "denied"}', None),
])
def test_a_text_agent_reads_only_a_json_tool_call(text, call):
    assert parse(text) == call
