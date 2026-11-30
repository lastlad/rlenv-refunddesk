"""The Tinker agent must give the tools to the model and read its tool calls back.

These tests do not use the Tinker service. A fake sampler returns the tokens
of answers that the real Inkling renderer makes.
"""
import json
from types import SimpleNamespace

import pytest

from evals.agent import ToolResult
from evals.agents.tinker_agent import TinkerAgent

pytest.importorskip("tinker_cookbook")
from tinker_cookbook.renderers.base import ToolCall as CookbookToolCall  # noqa: E402

TOOLS = [{"name": "list_orders", "description": "List the orders of a customer.",
          "input_schema": {"type": "object", "properties": {"customer": {"type": "string"}},
                           "required": ["customer"]}}]


class FakeSampler:
    """Returns the prepared answers, one for each call to sample()."""

    def __init__(self, answers):
        self.answers = list(answers)

    def sample(self, prompt, num_samples, sampling_params):
        tokens = self.answers.pop(0)
        return SimpleNamespace(result=lambda: SimpleNamespace(sequences=[SimpleNamespace(tokens=tokens)]))


def answer_tokens(renderer, message):
    """The tokens that the model writes for one assistant message."""
    model_input, weights = renderer.build_supervised_example([{"role": "user", "content": "hi"}, message])
    tokens = [t for chunk in model_input.chunks for t in getattr(chunk, "tokens", [])]
    return [t for t, w in zip(tokens, weights.tolist()) if w > 0]


def make_agent(answers):
    agent = TinkerAgent(sampler=FakeSampler([]))
    agent.sampler.answers = [answer_tokens(agent.renderer, a) for a in answers]
    return agent


def tool_call(name, **arguments):
    return {"role": "assistant", "content": "", "tool_calls": [CookbookToolCall(
        function=CookbookToolCall.FunctionBody(name=name, arguments=json.dumps(arguments)), id="x")]}


def test_the_tools_and_the_rulebook_go_into_the_prompt():
    agent = make_agent([])
    agent.reset({"customer": "C1", "message": "Refund my kettle."}, "THE RULEBOOK", TOOLS)
    prompt = agent.renderer.build_generation_prompt(agent.messages, effort=agent.effort)
    text = agent.renderer.tokenizer.decode([t for c in prompt.chunks for t in getattr(c, "tokens", [])])
    assert "THE RULEBOOK" in text and '"name":"list_orders"' in text and "Refund my kettle." in text


def test_a_tool_call_is_read_and_its_result_goes_back_to_the_model():
    agent = make_agent([tool_call("list_orders", customer="C1"),
                        {"role": "assistant", "content": "I am not sure what to do."}])
    agent.reset({"customer": "C1", "message": "Refund my kettle."}, "rules", TOOLS)
    call = agent.act(None)
    assert (call.name, call.arguments) == ("list_orders", {"customer": "C1"})
    # The second answer has no tool call: act() returns None, and the exam counts a step.
    assert agent.act(ToolResult("list_orders", {"orders": []}, None, 7)) is None
    tool_message = next(m for m in agent.messages if m["role"] == "tool")
    assert tool_message["name"] == "list_orders" and tool_message["content"] == '{"orders": []}'


def test_the_agent_needs_a_key_for_the_real_service(monkeypatch):
    monkeypatch.delenv("TINKER_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="TINKER_API_KEY"):
        TinkerAgent()
