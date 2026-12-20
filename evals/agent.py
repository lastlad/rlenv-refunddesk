"""The interface between the exam and an agent.

An agent is anything that can work a ticket: a scripted program, a model
behind an API, or an agent harness such as Claude Code. The exam talks to all
of them through the same two methods:

    agent.reset(ticket, rulebook, tools)   # a new ticket starts
    agent.act(last)                        # the next tool call, or None to stop

To test a new model or harness, write a class with these two methods. The
exam, the environment and the score card do not change.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional, Protocol


@dataclass
class ToolCall:
    """One tool call from the agent."""
    name: str
    arguments: dict


@dataclass
class ToolResult:
    """What the environment answered to the last tool call."""
    tool: str
    data: Any                   # the result of the tool; None if the call was rejected
    error: Optional[str]        # the error message; None if the call was accepted
    steps_left: int


class Agent(Protocol):
    name: str

    def reset(self, ticket: dict, rulebook: str, tools: list[dict]) -> None:
        """Start a new ticket.

        ticket:   {"customer": ..., "message": ...}; a v2 level 4 ticket has no customer
        rulebook: the refund policy, as text
        tools:    the MCP tool definitions: {"name", "description", "input_schema"}
        """

    def act(self, last: Optional[ToolResult]) -> Optional[ToolCall]:
        """Return the next tool call. `last` is None for the first call of a ticket.

        Return None if the agent has no tool call, for example when a model
        writes text that is not a tool call. The step still counts.
        """
