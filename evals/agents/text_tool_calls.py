"""Tool calls as plain text, for models that cannot receive tool definitions.

Some ways to run a model take only text: `claude -p`, or a local model through
mlx-lm. For these, the agent writes the tool definitions into the system
prompt, and the model answers with one tool call as JSON. These functions do
both parts.
"""
from __future__ import annotations

import json
from typing import Optional

from ..agent import ToolCall, ToolResult

ANSWER_FORMAT = """Answer with exactly one tool call per turn, as JSON and nothing else:
{"tool": "<tool name>", "arguments": {<arguments>}}"""


def system_prompt(rulebook: str, tools: list[dict]) -> str:
    """The rulebook, the MCP tool definitions and the answer format."""
    tool_text = "\n".join(json.dumps(t) for t in tools)
    return f"{rulebook}\n\nYour tools:\n{tool_text}\n\n{ANSWER_FORMAT}"


def first_message(ticket: dict) -> str:
    # A v2 level 4 ticket does not name the customer: the agent must ask.
    if "customer" not in ticket:
        return f"Ticket from an unknown customer: {ticket['message']}"
    return f"Ticket from customer {ticket['customer']}: {ticket['message']}"


def result_message(last: ToolResult) -> str:
    outcome = f"Error: {last.error}" if last.error else f"Result: {json.dumps(last.data)}"
    return f"{outcome}\n({last.steps_left} steps left)"


def parse(text: str) -> Optional[ToolCall]:
    """Read one JSON tool call. Return None for any other text."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    try:
        call = json.loads(text)
        name, arguments = call["tool"], call.get("arguments", {})
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(name, str) or not isinstance(arguments, dict):
        return None
    return ToolCall(name, arguments)
