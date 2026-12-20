# Refund desk on OpenEnv

This repository contains a reinforcement learning (RL) environment for
customer refund tickets. It uses [OpenEnv](https://huggingface.co/docs/openenv).

In each episode, an agent works one ticket. The agent uses tools on a
simulated order database. A reward function gives a score to the result.

The repository has two versions of the environment:

| Version | Package | Tickets | Difficulty |
|---|---|---|---|
| v1 | `refund_desk_v1_env/` | One item, 5 rules, 6 tools | Strong models get 100/100. Start here to learn the parts |
| v2 | `refund_desk_v2_env/` | Many lines, coupons, bundles, currencies and payments, in levels | Harder. The levels 1, 3, 4 and 5 are available now. Read [the v2 environment](docs/v2/1-environment.md) |

The rest of this page shows v1. v2 has the same parts.

For definitions of the terms and diagrams of each part, read
[docs/](docs/README.md).

## The task (v1)

The customer gives the name of an item, for example "I want a refund for my
kettle". The customer does not give the order number. The agent must do these
tasks:

1. Find the order.
2. Read the order record.
3. Check the customer.
4. Apply the refund policy.

The refund policy has 5 rules. Apply them in this sequence:

1. If the customer has a fraud flag, escalate the order to a human.
2. If the delivery was more than 30 days ago, deny the refund.
3. If the amount is more than $100, escalate the order to a human.
4. If the customer opened the item, refund half of the amount.
5. If no rule above applies, refund the full amount.

The tools are `list_orders`, `lookup_order`, `check_customer`, `issue_refund`,
`escalate` and `reply`. The `reply` tool ends the ticket. An episode has 8
steps maximum.

The customer message can contain false statements about dates or about the
item. Only the records are correct.

## What OpenEnv supplies

| Part | What OpenEnv supplies | What this repository writes |
|---|---|---|
| Tools | MCP tools. FastMCP makes each schema from the type hints and the docstring | 6 Python functions |
| Actions | `CallToolAction(tool_name=..., arguments=...)` and `ListToolsAction` | Nothing |
| Reward | The `Rubric` class. The environment applies it at the end of the episode | `verified_reward`, `naive_reward` and a small rubric for each |
| Server | `create_app()`: a web server with WebSocket, `/mcp`, `/schema` and `/health` endpoints | One call to `create_app()` |
| Client | `MCPToolClient` | `RefundDeskV1Env`, a small subclass |
| Checks | `openenv validate` | The tests in `tests/` |
| Deployment | A Dockerfile and a manifest (`openenv.yaml`), from `openenv init` | Nothing. You can push the environment to a Hugging Face Space |

## Files

```
refund_desk_v1_env/                 THE v1 ENVIRONMENT PACKAGE (made with `openenv init`)
  server/tasks.py                     prerequisite: the synthetic tickets and their orders
  server/policy.py                    prerequisite: the 5 rules, the answer key and the rulebook text
  server/refund_desk_v1_environment.py   the database, the 6 MCP tools and the episode
  server/rewards.py                   verified_reward and naive_reward, and their rubrics
  server/app.py                       the web server, from OpenEnv's create_app()
  models.py                           the first observation and the state
  client.py                           RefundDeskV1Env: the client for an agent
  openenv.yaml                        the OpenEnv manifest
refund_desk_v2_env/                 THE v2 ENVIRONMENT PACKAGE: the same parts, and also
  server/money.py                     the coupon split, in whole cents
  server/dates.py                     days between two calendar dates
  server/fx.py                        currencies and synthetic exchange rates
evals/                              THE EXAM: test a model or an agent
  run_exam.py                         the command
  exam.py                             the exam loop, for any environment version
  exams/v1.py, exams/v2.py            the tickets and the score card of each version
  baselines.py                        scripted v2 agents: one correct, the others with one mistake or a cheat
  agent.py                            the Agent interface: reset() and act()
  agents/claude_code.py               Claude, through the Claude Code harness
  agents/tinker_agent.py              a model on Thinking Machines' Tinker service, for example Inkling-2-Mini
  agents/mlx_agent.py                 a local model on this Mac with MLX, for example Gemma 4
  agents/text_tool_calls.py           tool definitions in the prompt, and JSON tool calls, for text-only agents
results/v1/                         saved v1 score cards, one file for each agent
tests/v1/, tests/v2/                the tests of each version
  test_environment.py                 one test for each type of environment defect
  test_rewards.py                     one test for each type of episode score
  test_exam.py                        one test for each type of score card
docs/v1/, docs/v2/                  diagrams of all parts and how they connect
```

## Setup

You need [uv](https://docs.astral.sh/uv/) and Python 3.12.

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e refund_desk_v1_env -e refund_desk_v2_env pytest tinker-cookbook mlx-lm==0.31.3
```

`mlx-lm` runs local models and needs an Apple Silicon Mac. The other packages
run on any computer.

To test a model on Tinker, copy `.env.example` to `.env`. Then paste your
Tinker API key after `TINKER_API_KEY=`.

## Commands

Run the tests:

```bash
.venv/bin/python -m pytest -q tests
```

Run the v1 server on port 8000. For v2, use `refund_desk_v2_env`:

```bash
.venv/bin/python -m refund_desk_v1_env.server.app --port 8000
```

To work a ticket by hand in a browser, set `ENABLE_WEB_INTERFACE=true`
before you start the server. Then open `http://127.0.0.1:8000/web`.

Validate the manifest, and then the running server:

```bash
.venv/bin/openenv validate refund_desk_v1_env --level static --skip-build
```

```bash
.venv/bin/openenv validate --url http://127.0.0.1:8000
```

## Use the environment from Python

```python
from refund_desk_v1_env import CallToolAction, RefundDeskV1Env

with RefundDeskV1Env(base_url="http://127.0.0.1:8000").sync() as env:
    start = env.reset(seed=1_000_002)                 # rules="changed" gives other rule numbers
    print(start.observation.ticket, start.observation.rulebook)
    result = env.step(CallToolAction(tool_name="list_orders",
                                     arguments={"customer": start.observation.ticket["customer"]}))
    print(result.observation.result, result.observation.metadata)   # {'steps_left': 7}
```

A training loop must use `env.step()`. The client also has `env.call_tool()`,
but that method does not count steps or give a reward. For the reason, read
[the episode flow](docs/v1/2-episode-flow.md).

## Test a model

The v1 exam gives the same 100 tickets to an agent and records a score card in
`results/v1/`. The command starts the environment server for you:

```bash
.venv/bin/python -m evals.run_exam claude-code --tickets 100
```

```bash
.venv/bin/python -m evals.run_exam tinker --tickets 100
```

```bash
.venv/bin/python -m evals.run_exam mlx --tickets 100
```

The ClaudeCode agent uses the Claude Code command-line tool and your login.
The Tinker agent tests ThinkingMachines models (Inkling-2-Mini) on Tinker.
The MLX agent tests on a Mac for Apple Silicon.
To test a different model or harness, write a class with `reset()` and
`act()`. For the procedure, read [the exam](docs/v1/4-exam.md).

To use the v2 tickets, add `--env v2`. Add `--level 1` for one level only:

```bash
.venv/bin/python -m evals.run_exam claude-code --env v2 --tickets 0
```

`--tickets 0` gives the full exam. The v2 exam does not save score cards
until all its levels are built.
