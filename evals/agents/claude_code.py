"""Claude as an agent, through the Claude Code harness (`claude -p`).

The agent runs the Claude Code command-line tool once for each step. The tool
uses the account that you logged in to, so you do not need an API key.

`claude -p` cannot receive custom tool definitions. For this reason, the agent
puts the MCP tool definitions from the environment into the system prompt, and
Claude answers with one tool call as JSON. All Claude Code tools, connectors
and settings are off, so Claude can only answer with text.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import Optional

from ..agent import ToolCall, ToolResult

MODEL = "claude-haiku-5-5"

ANSWER_FORMAT = """Answer with exactly one tool call per turn, as JSON and nothing else:
{"tool": "<tool name>", "arguments": {<arguments>}}"""


class ClaudeCodeAgent:
    def __init__(self, model: str = MODEL):
        self.cli = shutil.which("claude") or os.path.expanduser("~/.claude/local/claude")
        if not os.path.exists(self.cli):
            raise RuntimeError("Claude Code CLI not found. Install it and run `claude` once to log in.")
        self.model = model
        self.name = "claude_code"
        self.input_tokens = 0
        self.output_tokens = 0

    def reset(self, ticket: dict, rulebook: str, tools: list[dict]) -> None:
        tool_text = "\n".join(json.dumps(t) for t in tools)
        self.system_prompt = f"{rulebook}\n\nYour tools:\n{tool_text}\n\n{ANSWER_FORMAT}"
        self.turns = [f"Ticket from customer {ticket['customer']}: {ticket['message']}"]

    def act(self, last: Optional[ToolResult]) -> Optional[ToolCall]:
        if last is not None:
            outcome = f"Error: {last.error}" if last.error else f"Result: {json.dumps(last.data)}"
            self.turns.append(f"{outcome}\n({last.steps_left} steps left)")
        text = self._ask("\n\n".join(self.turns) + "\n\nReply with your next tool call.")
        self.turns.append(f"Your tool call: {text}")
        return _parse(text)

    def _ask(self, prompt: str) -> str:
        proc = subprocess.run(
            [self.cli, "-p", prompt,
             "--system-prompt", self.system_prompt,
             "--model", self.model,
             "--tools", "",
             "--strict-mcp-config",         # no connectors
             "--setting-sources", "",       # ignore user and project settings
             "--no-session-persistence",
             "--output-format", "json"],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300)
        try:
            out = json.loads(proc.stdout)
        except ValueError:
            raise RuntimeError(f"claude CLI failed: {(proc.stderr or proc.stdout).strip()[:500]}")
        if out.get("is_error"):
            raise RuntimeError(f"claude CLI error: {out.get('result')}")
        usage = out.get("usage", {})
        self.input_tokens += (usage.get("input_tokens", 0) + usage.get("cache_read_input_tokens", 0)
                              + usage.get("cache_creation_input_tokens", 0))
        self.output_tokens += usage.get("output_tokens", 0)
        return (out.get("result") or "").strip()


def _parse(text: str) -> Optional[ToolCall]:
    """Read one JSON tool call. Return None for any other text."""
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
