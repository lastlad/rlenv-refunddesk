"""The exam: the same tickets for every agent, scored with verified_reward.

This file runs an exam on any environment. What is specific to one
environment (its seeds, its client, its score card) is in an exam spec in
`evals/exams/`. The exam connects to the environment server as a client, in
simulation mode: each tool call goes through `step()`, so it counts as a step
and the episode gets a reward at the end. The exam never reads the answer
until the episode is over.
"""
from __future__ import annotations

import importlib
import json
import pathlib
import threading
import time

from openenv.core.env_server.mcp_types import CallToolAction, ListToolsAction

from .agent import Agent, ToolCall, ToolResult
from .exams import EXAMS, ExamSpec

RESULTS = pathlib.Path(__file__).resolve().parent.parent / "results"
NOT_A_TOOL_CALL = "not_a_tool_call"


def run_exam(agent: Agent, base_url: str, n_tickets: int | None = None, options: dict | None = None,
             show: bool = True, save: bool = True, exam: str | ExamSpec = "v1") -> dict:
    """Give the first `n_tickets` exam tickets to the agent and return the score card.

    A score card is saved to results/ only for the full exam of a frozen exam
    spec, so a short test run never replaces a real result.
    """
    spec = EXAMS[exam] if isinstance(exam, str) else exam
    options = spec.check_options(options or {})
    tickets = spec.tickets(options)
    n_tickets = len(tickets) if n_tickets is None else n_tickets
    card = spec.new_card(agent.name, options, n_tickets)
    steps = 0
    with spec.client()(base_url=base_url).sync() as env:
        tools = [{"name": t.name, "description": t.description, "input_schema": t.input_schema}
                 for t in env.step(ListToolsAction()).observation.tools]
        for seed, reset_kwargs in tickets[:n_tickets]:
            episode = _work_ticket(env, agent, seed, reset_kwargs, tools, show)
            spec.add_episode(card, episode["metadata"], episode["reply"])
            steps += episode["steps"]
    card["mean_steps"] = round(steps / n_tickets, 2)
    if save and spec.frozen and n_tickets == len(tickets):
        folder = RESULTS / spec.results_folder(options)
        folder.mkdir(parents=True, exist_ok=True)
        card["saved_to"] = str((folder / f"{agent.name}.json").relative_to(RESULTS.parent))
        (folder / f"{agent.name}.json").write_text(json.dumps(card, indent=2) + "\n")
    return card


def _work_ticket(env, agent: Agent, seed: int, reset_kwargs: dict, tools: list, show: bool) -> dict:
    start = env.reset(seed=seed, **reset_kwargs).observation
    agent.reset(start.ticket, start.rulebook, tools)
    if show:
        print(f"\nTicket {seed}: {start.ticket['message']}")
    last, reply, steps = None, None, 0
    while True:
        call = agent.act(last)
        if call is None:
            # The environment rejects an unknown tool name, and the step counts.
            call = ToolCall(NOT_A_TOOL_CALL, {})
        result = env.step(CallToolAction(tool_name=call.name, arguments=call.arguments))
        steps += 1
        observation = result.observation
        error = observation.error.message if observation.error else None
        if call.name == NOT_A_TOOL_CALL:
            error = "Your answer was not a tool call. Answer with exactly one tool call."
        if call.name == "reply" and error is None:
            reply = call.arguments.get("resolution")
        if show:
            print(f"  {call.name}({json.dumps(call.arguments)})" + (f"   <- rejected: {error}" if error else ""))
            if call.name == "ask_customer" and error is None:
                print(f"    customer: {_data(observation.result)['answer']}")
        if result.done:
            info = observation.metadata
            if show:
                verdict = "ok" if info["true_success"] else f"FAIL (should be {info['case']})"
                if info.get("violations"):
                    verdict += f"; broke a rule: {info['violations'][0]}"
                print(f"  => {verdict}   reward {result.reward:+.2f}")
            return {"metadata": info, "reply": reply, "steps": steps}
        last = ToolResult(call.name, _data(observation.result), error, observation.metadata["steps_left"])


def _data(result):
    """The tool result arrives as JSON. The tool's own value is under "data"."""
    return result.get("data") if isinstance(result, dict) else result


def print_card(card: dict, exam: str = "v1") -> None:
    EXAMS[exam].print_card(card)
    print(f"  mean steps for each ticket: {card['mean_steps']}")
    if "saved_to" in card:
        print(f"  saved to {card['saved_to']}")


def start_local_server(app: str = "refund_desk_v1_env.server.app:app", port: int | None = None) -> str:
    """Run an environment server in this program, on a background thread.

    `app` is "module:attribute". Without a port, the operating system selects
    a free port.
    """
    import socket

    import uvicorn

    module_name, _, attribute = app.partition(":")
    asgi_app = getattr(importlib.import_module(module_name), attribute)
    if port is None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(asgi_app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError(f"the server could not start: is port {port} already in use?")
        time.sleep(0.05)
    return f"http://127.0.0.1:{port}"
