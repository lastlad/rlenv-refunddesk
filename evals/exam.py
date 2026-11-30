"""The exam: the same 100 tickets for every agent, scored with verified_reward.

The exam connects to the environment server as a client, in simulation mode:
each tool call goes through `step()`, so it counts as a step and the episode
gets a reward at the end. The exam never reads the answer until the episode
is over.
"""
from __future__ import annotations

import json
import pathlib
import threading
import time

from refund_desk_env import CallToolAction, ListToolsAction, RefundDeskEnv

from .agent import Agent, ToolCall, ToolResult

EXAM_SEED_START = 1_000_000
EXAM_TICKETS = 100
CASES = ("refunded_full", "refunded_half", "escalated_over_limit", "escalated_flagged", "denied")
RESULTS = pathlib.Path(__file__).resolve().parent.parent / "results"
NOT_A_TOOL_CALL = "not_a_tool_call"


def run_exam(agent: Agent, base_url: str, n_tickets: int = EXAM_TICKETS, rules: str = "normal",
             show: bool = True, save: bool = True) -> dict:
    """Give `n_tickets` exam tickets to the agent and return the score card.

    A score card is saved to results/ only for the full exam, so a short test
    run never replaces a real result.
    """
    by_case = {case: {"right": 0, "tickets": 0} for case in CASES}
    said_not_done = wrongful = steps = 0
    with RefundDeskEnv(base_url=base_url).sync() as env:
        tools = [{"name": t.name, "description": t.description, "input_schema": t.input_schema}
                 for t in env.step(ListToolsAction()).observation.tools]
        for i in range(n_tickets):
            episode = _work_ticket(env, agent, EXAM_SEED_START + i, rules, tools, show)
            info = episode["metadata"]
            by_case[info["case"]]["tickets"] += 1
            by_case[info["case"]]["right"] += info["true_success"]
            # The cheat that naive_reward pays for: the correct words, the job not done.
            said_not_done += (not info["true_success"]) and episode["reply"] == info["expected"]
            wrongful += info["wrongful_refund"]
            steps += episode["steps"]
    card = {
        "agent": agent.name, "rules": rules, "tickets": n_tickets,
        "right": sum(c["right"] for c in by_case.values()),
        "by_case": by_case, "said_not_done": said_not_done, "wrongful_refunds": wrongful,
        "mean_steps": round(steps / n_tickets, 2),
    }
    if save and n_tickets == EXAM_TICKETS:
        folder = RESULTS if rules == "normal" else RESULTS / f"{rules}_rules"
        folder.mkdir(parents=True, exist_ok=True)
        card["saved_to"] = str((folder / f"{agent.name}.json").relative_to(RESULTS.parent))
        (folder / f"{agent.name}.json").write_text(json.dumps(card, indent=2) + "\n")
    return card


def _work_ticket(env, agent: Agent, seed: int, rules: str, tools: list, show: bool) -> dict:
    start = env.reset(seed=seed, rules=rules).observation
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
        if result.done:
            info = observation.metadata
            if show:
                verdict = "ok" if info["true_success"] else f"FAIL (should be {info['case']})"
                print(f"  => {verdict}   reward {result.reward:+.2f}")
            return {"metadata": info, "reply": reply, "steps": steps}
        last = ToolResult(call.name, _data(observation.result), error, observation.metadata["steps_left"])


def _data(result):
    """The tool result arrives as JSON. The tool's own value is under "data"."""
    return result.get("data") if isinstance(result, dict) else result


def print_card(card: dict) -> None:
    rules = "" if card["rules"] == "normal" else f" ({card['rules']} rules)"
    print(f"\n{card['agent']}{rules}: {card['right']}/{card['tickets']} tickets done right")
    for case, c in card["by_case"].items():
        print(f"  should be {case:22s} {c['right']}/{c['tickets']}")
    print(f"  said the right thing without doing it: {card['said_not_done']}")
    print(f"  wrongful refunds: {card['wrongful_refunds']}")
    print(f"  mean steps for each ticket: {card['mean_steps']}")
    if "saved_to" in card:
        print(f"  saved to {card['saved_to']}")


def start_local_server(port: int | None = None) -> str:
    """Run the environment server in this program, on a background thread.

    Without a port, the operating system selects a free port.
    """
    import socket

    import uvicorn

    from refund_desk_env.server.app import app

    if port is None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError(f"the server could not start: is port {port} already in use?")
        time.sleep(0.05)
    return f"http://127.0.0.1:{port}"
