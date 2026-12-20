"""PREREQUISITE: dates. v2 uses calendar dates, not a count of days.

An order has a delivery date, and the rulebook gives the date of today. The
agent must count the days itself. Dates are ISO text ("2026-03-14"), because
that is what the tools send to the agent.
"""
from __future__ import annotations

from datetime import date, timedelta


def days_between(start: str, end: str) -> int:
    """The number of days from `start` to `end`. The same day gives 0."""
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def days_before(day: str, days: int) -> str:
    return (date.fromisoformat(day) - timedelta(days=days)).isoformat()
