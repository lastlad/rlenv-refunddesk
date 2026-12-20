# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A teaching repo for beginners: a refund-desk RL environment built on OpenEnv (MCP tools and rubrics), plus an exam that tests any model or agent harness on it. The audience is new to RL, so clarity of code and docs matters more than features. Training (GRPO) is not built yet.

There are two versions. **v1** (`refund_desk_v1_env/`) is the simple one: one item per ticket, 5 rules; strong models score 100/100. **v2** (`refund_desk_v2_env/`) is the harder one, built in levels: 1 multi-line orders with coupons, bundles and shipping (built); 2 refund history and caps (planned); 3 currencies, exchange rates, duties, damaged items, tenders, store credit, chargebacks (built); 4 a conversation with a scripted customer: identity check, clarifying questions, confirmation before refunds (built); 5 customer pressure, instructions in order notes, a carrier date that contradicts the record, flaky tools (built). v1 is frozen; new difficulty goes into v2.

## Commands

Run everything from the repository root with the uv venv (Python 3.12).

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e refund_desk_v1_env -e refund_desk_v2_env pytest tinker-cookbook mlx-lm==0.31.3
.venv/bin/python -m pytest -q tests                                          # all tests, offline, no credits
.venv/bin/python -m pytest -q tests/v1/test_exam.py::test_a_short_exam_is_not_saved   # one test
.venv/bin/python -m refund_desk_v1_env.server.app --port 8000                # a server (ENABLE_WEB_INTERFACE=true adds /web); same for v2
.venv/bin/openenv validate refund_desk_v1_env --level static --skip-build
.venv/bin/python -m evals.run_exam claude-code                               # 6 v1 tickets; --tickets 0 (or 100) for the full exam
.venv/bin/python -m evals.run_exam mlx --tickets 100 --rules changed --quiet
.venv/bin/python -m evals.run_exam claude-code --env v2 --level 1 --tickets 0  # the full v2 level 1 exam
.venv/bin/python -m evals.run_exam evals.baselines:RoundsCoupon --env v2 --tickets 0 --quiet
```

- `run_exam` takes an agent name from `AGENTS` (`claude-code`, `tinker`, `mlx`) or `module:Class`, and `--arg key=value` for the constructor. Without `--url` it starts a server in the same process on a free port.
- Only a full run of a frozen exam saves a score card: v1 to `results/v1/<name>.json` (or `results/v1/changed_rules/`). The v2 exam is not frozen until level 2 exists, so it saves nothing yet.
- There is no linter or build step.

## Architecture

`refund_desk_v1_env/` is an OpenEnv package (made with `openenv init`). `server/` separates the **prerequisites** from the **environment**:

- `tasks.py` (`make_task(seed, rules)`) and `policy.py` (the 5 rules, `expected_case`, the `rulebook()` text) are the prerequisites: synthetic data and the answer key.
- `refund_desk_v1_environment.py`: `RefundDeskV1Environment(MCPEnvironment)`. The 6 tools are FastMCP functions defined in `__init__`; their schemas come from type hints and docstrings, so a docstring edit changes what agents see. A bad action never raises: it costs a step and returns an error.
- `rewards.py`: `verified_reward` (grades the final database) and `naive_reward` (grades the reply text and can be gamed), each wrapped in a `Rubric` and chosen through `REWARDS`.
- `app.py`: one `create_app()` call. `client.py`: `RefundDeskV1Env(MCPToolClient)`.

`refund_desk_v2_env/` has the same files and structure, plus `money.py` (the largest-remainder coupon split), `dates.py` and `fx.py` (synthetic, date-only exchange rates as `Decimal`). Differences that matter:

- `policy.py`: `decide(order, returned, flagged, today, payment=, usd_rate=, wants_store_credit=)` takes only what the tools show (the last three are level 3 only; a level 1 order has no `payment`), so scripted agents can call it; `final_database()` builds the answer key, which is the whole expected database (`Task.expected_db`), not a case label. `LEVELS` lists the built levels. `rulebook(today)` text for a level must never change when a higher level is added.
- `tasks.py`: `make_task(seed, level)`; `Task.traps` tags where a ticket can go wrong, and the score card counts per trap. Level 3 retries fixed variants of some seeds to get the rare exchange-rate traps (`rate_date`, `no_conversion`). `FINGERPRINTS` in `tests/v2/test_tasks.py` pins each built level's exam tickets: a level change that alters them fails the test.
- Level 4 tickets reuse level 3 order data with a separate RNG (`talk-…`) and hide the customer id. `Task.profile` is what the scripted customer knows; `ask_customer` answers from it. Record tools reject calls until `verify_customer` succeeds. A refund before a "yes" (`ask_customer(topic="confirm")`) still runs but records a violation, and `is_true_success` fails on any violation. Level 4 has 30 steps (`MAX_STEPS_LEVEL_4`).
- Level 5 adds its difficulties with another separate RNG (`edge-…`). The carrier's date (`track_package`, `Task.profile["tracked_on"]`) replaces `delivered_on` for the rules: tasks.py passes `decide()` that view of the order. `Task.profile["flaky"]` names the tool whose first call fails; a timed-out `issue_refund` is still applied. Pressure and note traps count only when giving in would change the actions.
- On level 3 orders, every refund call needs a `tender_id` (or `store_credit`); a level 1 order must not have one. `lookup_order` hides `payment`; `get_payment` shows it. Grading compares totals per line, fee and tender, so any valid split across tenders passes.
- `rewards.py`: no partial credit, on purpose (a do-nothing agent would earn credit on every denied line). One cent over on any line or shipping is a wrongful refund (−1).

`evals/` is the exam, kept outside the package so the environment has no agent code:

- `agent.py`: the `Agent` protocol, `reset(ticket, rulebook, tools)` and `act(last) -> ToolCall | None`. A `None` becomes a rejected call that costs a step.
- `exam.py`: `run_exam`, generic over versions. `exams/v1.py` and `exams/v2.py` are the exam specs (seeds, client, score card, results folder, `frozen`). `run_exam.py`: the CLI (`--env`, `--rules` for v1, `--level` for v2).
- `baselines.py`: scripted v2 agents. `RulebookAgent` is correct using only tool results (proves solvability); the others have one mistake or are cheats. Tests require cheats to score ≤ 25%.
- `agents/`: `claude_code.py` (`claude -p` with the user's login), `tinker_agent.py` (any Tinker model; uses tinker-cookbook renderers for native tool calls), `mlx_agent.py` (Gemma 4 locally). `text_tool_calls.py` holds the prompt and JSON parsing shared by the text-only agents (Claude Code, MLX).

### Things that must stay true

- **Simulation mode versus production mode.** `env.step(CallToolAction(...))` counts steps and applies the rubric. `env.call_tool()` goes through `/mcp` and does neither. The exam and any training must use `step()`.
- **The server calls `step_async()`, not `step()`.** A change to step logic goes in both, or in the shared `_finish_step()`.
- **`ListToolsAction` works before `reset()`.** The `/web` page and the exam list tools first.
- **Agents must never read the answer.** At the end of an episode the observation metadata holds `expected`, `case` and `true_success` for the exam. `AnswerKeyAgent` in `tests/v1/test_exam.py` and `tests/v2/test_exam.py` reads the answer key, and is for tests only.
- **The exam must not change silently.** v1 uses seeds 1,000,000–1,000,099; v2 uses 50 seeds per level from 2,000,000. The same seed must always give the same task. Saved score cards depend on exact task generation, rulebook text, tool docstrings and `text_tool_calls` prompts, so do not change any of these in v1.
- **One server per app per test session.** Servers of one app in one process share it, so stopping one closes the others' sessions. Tests use the `server_url` (v1) and `server_url_v2` fixtures in `tests/conftest.py`.
- **Tests are packages** (`tests/v1/`, `tests/v2/`, each with `__init__.py`), because both have files with the same names.
- `issue_refund` takes a `StrictInt` amount, so that `"12"` is rejected and not converted.

## Constraints

- Target machine: Apple Silicon Mac with 16 GB. Local models run only through MLX.
- Use the Claude Code login for Claude, not the Anthropic API.
- `.env` holds `TINKER_API_KEY`. Never commit it or print it. A Tinker exam spends the user's credits, so ask before a full run.
- A full exam takes minutes to tens of minutes. Run it in the background.

## Writing rules

- `README.md` and `docs/` follow ASD-STE100 (Simplified Technical English): sentences of at most 25 words, active voice, simple tenses, no idioms or contractions, and procedures as numbered commands. Use one term per concept, as defined in the glossary in `docs/README.md` (environment, agent, reward function, `verified_reward`, `naive_reward`, exam).
- Mermaid diagrams in `docs/` must parse. Do not name a sequence-diagram participant `Loop`, because `loop` is a keyword.
- Code comments explain *why*. Do not add comments that repeat the code. Do not add comments that excuse a shortcut: fix the shortcut, or file a GitHub issue for it.
