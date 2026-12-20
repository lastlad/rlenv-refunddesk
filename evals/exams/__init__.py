"""One exam spec for each environment version.

An exam spec says which tickets the exam uses, which client connects to the
environment, and how the score card counts the results. `evals/exam.py` runs
any spec in the same way.
"""
from __future__ import annotations

import importlib
from typing import Protocol


class ExamSpec(Protocol):
    name: str
    app: str            # the server app, as "module:attribute"
    frozen: bool        # only a frozen exam saves score cards
    options: dict       # option name -> allowed values; the first value is the default

    def client(self) -> type:
        """The MCPToolClient subclass for this environment."""

    def tickets(self, options: dict) -> list[tuple[int, dict]]:
        """All exam tickets, in order: (seed, keyword arguments for reset)."""

    def new_card(self, agent: str, options: dict, n_tickets: int) -> dict: ...

    def add_episode(self, card: dict, info: dict, reply: str | None) -> None:
        """Count one finished episode. `info` is the metadata of the last observation."""

    def results_folder(self, options: dict) -> str:
        """The folder in results/ for a saved score card."""

    def print_card(self, card: dict) -> None: ...

    def check_options(self, options: dict) -> dict:
        """Fill in the default options, and reject an unknown option or value."""


class BaseExamSpec:
    """The parts that are the same for each spec."""
    options: dict = {}

    def check_options(self, options: dict) -> dict:
        unknown = set(options) - set(self.options)
        if unknown:
            raise ValueError(f"exam {self.name} has no option {sorted(unknown)}; use {list(self.options)}")
        checked = {key: values[0] for key, values in self.options.items()}
        for key, value in options.items():
            if value not in self.options[key]:
                raise ValueError(f"{key} must be one of {list(self.options[key])}")
            checked[key] = value
        return checked


class _LazyExams(dict):
    """Import a spec only when it is used, so v1 works without the v2 package."""
    SPECS = {"v1": "evals.exams.v1:V1Exam", "v2": "evals.exams.v2:V2Exam"}

    def __missing__(self, name):
        if name not in self.SPECS:
            raise KeyError(f"unknown exam {name!r}: use one of {list(self.SPECS)}")
        module_name, _, class_name = self.SPECS[name].partition(":")
        self[name] = getattr(importlib.import_module(module_name), class_name)()
        return self[name]


EXAMS = _LazyExams()
