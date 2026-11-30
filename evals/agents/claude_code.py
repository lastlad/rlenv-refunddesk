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
from . import text_tool_calls

MODEL = "claude-haiku-5-5"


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
        self.system_prompt = text_tool_calls.system_prompt(rulebook, tools)
        self.turns = [text_tool_calls.first_message(ticket)]

    def act(self, last: Optional[ToolResult]) -> Optional[ToolCall]:
        if last is not None:
            self.turns.append(text_tool_calls.result_message(last))
        text = self._ask("\n\n".join(self.turns) + "\n\nReply with your next tool call.")
        self.turns.append(f"Your tool call: {text}")
        return text_tool_calls.parse(text)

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

