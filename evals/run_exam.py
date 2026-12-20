"""Give the exam to an agent, and show its score card.

    .venv/bin/python -m evals.run_exam claude-code                  # Claude, a short test: 6 v1 tickets
    .venv/bin/python -m evals.run_exam claude-code --tickets 100    # Claude, the full v1 exam
    .venv/bin/python -m evals.run_exam claude-code --rules changed  # the same tickets, other rule numbers
    .venv/bin/python -m evals.run_exam claude-code --env v2 --level 1   # the harder v2 environment
    .venv/bin/python -m evals.run_exam tinker                       # Inkling-2-Mini on Tinker
    .venv/bin/python -m evals.run_exam tinker --arg effort=0.6      # with more thinking
    .venv/bin/python -m evals.run_exam mlx                          # Gemma 4 on this Mac, with MLX
    .venv/bin/python -m evals.run_exam my_package.my_module:MyAgent --arg model=xyz

The agent is a name from AGENTS, or "module:Class" for any class that
implements evals.agent.Agent. Each `--arg key=value` goes to the constructor
of the agent.

The command reads secrets from the .env file.
Without --url, the command starts the environment server in this program.
A run of the full v1 exam saves its score card to results/v1/.
"""
from __future__ import annotations

import argparse
import importlib
import pathlib
import sys

from dotenv import load_dotenv

from .exam import print_card, run_exam, start_local_server
from .exams import EXAMS

AGENTS = {
    "claude-code": "evals.agents.claude_code:ClaudeCodeAgent",
    "tinker": "evals.agents.tinker_agent:TinkerAgent",
    "mlx": "evals.agents.mlx_agent:MLXAgent",
}


def load_agent(spec: str, kwargs: dict):
    module_name, _, class_name = AGENTS.get(spec, spec).partition(":")
    if not class_name:
        sys.exit(f"unknown agent {spec!r}: use one of {list(AGENTS)} or module:Class")
    return getattr(importlib.import_module(module_name), class_name)(**kwargs)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("agent", help=f"one of {list(AGENTS)}, or module:Class")
    parser.add_argument("--env", choices=list(EXAMS.SPECS), default="v1", help="the environment version")
    parser.add_argument("--tickets", type=int, default=6, help="0 for the full exam (100 tickets in v1)")
    parser.add_argument("--rules", help="v1 only: normal (default) or changed")
    parser.add_argument("--level", help="v2 only: all (default) or one level number")
    parser.add_argument("--url", help="a running environment server; default: start one here")
    parser.add_argument("--name", help="the name for the score card; default: the name of the agent")
    parser.add_argument("--arg", action="append", default=[], metavar="KEY=VALUE",
                        help="an argument for the agent constructor, for example model=claude-sonnet-5-5")
    parser.add_argument("--quiet", action="store_true", help="do not show each tool call")
    args = parser.parse_args(argv)

    load_dotenv(pathlib.Path(__file__).resolve().parent.parent / ".env")
    agent = load_agent(args.agent, dict(a.split("=", 1) for a in args.arg))
    if args.name:
        agent.name = args.name
    options = {key: getattr(args, key) for key in ("rules", "level") if getattr(args, key) is not None}
    spec = EXAMS[args.env]
    try:
        spec.check_options(options)
        url = args.url or start_local_server(spec.app)
        card = run_exam(agent, url, args.tickets or None, options, show=not args.quiet, exam=args.env)
    except (RuntimeError, ValueError) as e:
        sys.exit(str(e))
    print_card(card, args.env)
    if hasattr(agent, "input_tokens"):
        print(f"  model: {agent.model}   tokens: {agent.input_tokens:,} in, {agent.output_tokens:,} out")


if __name__ == "__main__":
    main()
