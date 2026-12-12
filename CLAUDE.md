# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A teaching repo for beginners: a refund-desk RL environment built on OpenEnv (MCP tools and rubrics), plus an exam that tests any model or agent harness on it. The audience is new to RL, so clarity of code and docs matters more than features. Training (GRPO) is not built yet.

## Commands

Run everything from the repository root with the uv venv (Python 3.12).

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e refund_desk_env pytest tinker-cookbook mlx-lm==0.31.3
.venv/bin/python -m pytest -q tests                                          # all tests, offline, no credits
.venv/bin/python -m pytest -q tests/test_exam.py::test_a_short_exam_is_not_saved   # one test
.venv/bin/python -m refund_desk_env.server.app --port 8000                   # the server (ENABLE_WEB_INTERFACE=true adds /web)
.venv/bin/openenv validate refund_desk_env --level static --skip-build
.venv/bin/python -m evals.run_exam claude-code                               # 6 tickets; --tickets 100 for the full exam
.venv/bin/python -m evals.run_exam mlx --tickets 100 --rules changed --quiet
(cd lean && lake build)                                                      # the Lean proofs (needs elan)
```

- `run_exam` takes an agent name from `AGENTS` (`claude-code`, `tinker`, `mlx`) or `module:Class`, and `--arg key=value` for the constructor. Without `--url` it starts a server in the same process on a free port.
- Only a 100-ticket run saves a score card, to `results/<name>.json` (or `results/changed_rules/`).
- There is no linter. The only build step is `lake build` for the Lean proofs in `lean/`.

## Architecture

`refund_desk_env/` is the OpenEnv package (made with `openenv init`). `server/` separates the **prerequisites** from the **environment**:

- `tasks.py` (`make_task(seed, rules)`) and `policy.py` (the 5 rules, `expected_case`, the `rulebook()` text) are the prerequisites: synthetic data and the answer key.
- `refund_desk_environment.py`: `RefundDeskEnvironment(MCPEnvironment)`. The 6 tools are FastMCP functions defined in `__init__`; their schemas come from type hints and docstrings, so a docstring edit changes what agents see. A bad action never raises: it costs a step and returns an error.
- `rewards.py`: `verified_reward` (grades the final database) and `naive_reward` (grades the reply text and can be gamed), each wrapped in a `Rubric` and chosen through `REWARDS`.
- `app.py`: one `create_app()` call. `client.py`: `RefundDeskEnv(MCPToolClient)`.

`evals/` is the exam, kept outside the package so the environment has no agent code:

- `agent.py`: the `Agent` protocol, `reset(ticket, rulebook, tools)` and `act(last) -> ToolCall | None`. A `None` becomes a rejected call that costs a step.
- `exam.py`: `run_exam` and the score card. `run_exam.py`: the CLI.
- `agents/`: `claude_code.py` (`claude -p` with the user's login), `tinker_agent.py` (any Tinker model; uses tinker-cookbook renderers for native tool calls), `mlx_agent.py` (Gemma 4 locally). `text_tool_calls.py` holds the prompt and JSON parsing shared by the text-only agents (Claude Code, MLX).

### Things that must stay true

- **Simulation mode versus production mode.** `env.step(CallToolAction(...))` counts steps and applies the rubric. `env.call_tool()` goes through `/mcp` and does neither. The exam and any training must use `step()`.
- **The server calls `step_async()`, not `step()`.** A change to step logic goes in both, or in the shared `_finish_step()`.
- **`ListToolsAction` works before `reset()`.** The `/web` page and the exam list tools first.
- **Agents must never read the answer.** At the end of an episode the observation metadata holds `expected`, `case` and `true_success` for the exam. `AnswerKeyAgent` in `tests/test_exam.py` reads the answer key, and is for tests only.
- **The exam must not change silently.** It uses seeds 1,000,000–1,000,099, and the same seed must always give the same task. Saved score cards depend on exact task generation, rulebook text, tool docstrings and `text_tool_calls` prompts.
- **One server per test session.** Servers in one process share the same app, so stopping one closes the others' sessions. Tests use the `server_url` fixture in `conftest.py`.
- `issue_refund` takes a `StrictInt` amount, so that `"12"` is rejected and not converted.
- **`lean/` mirrors `policy.py` and `rewards.py`.** A change to a rule or a reward goes in the Lean copy too. `tests/test_lean_policy.py` compares the two policies on boundary inputs and fails if a proof breaks or uses `sorry`.

## Constraints

- Target machine: Apple Silicon Mac with 16 GB. Local models run only through MLX.
- Use the Claude Code login for Claude, not the Anthropic API.
- `.env` holds `TINKER_API_KEY`. Never commit it or print it. A Tinker exam spends the user's credits, so ask before a full run.
- A full exam takes minutes to tens of minutes. Run it in the background.

## Writing rules

- `README.md` and `docs/` follow ASD-STE100 (Simplified Technical English): sentences of at most 25 words, active voice, simple tenses, no idioms or contractions, and procedures as numbered commands. Use one term per concept, as defined in the glossary in `docs/README.md` (environment, agent, reward function, `verified_reward`, `naive_reward`, exam).
- Mermaid diagrams in `docs/` must parse. Do not name a sequence-diagram participant `Loop`, because `loop` is a keyword.
- Code comments explain *why*. Do not add comments that repeat the code. Do not add comments that excuse a shortcut: fix the shortcut, or file a GitHub issue for it.
