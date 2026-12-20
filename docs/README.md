# How this project works

This project contains an RL environment for customer refund tickets. The
environment uses OpenEnv. An agent uses tools on a simulated order database,
and a reward function gives a score to each ticket that the agent completes.

The project has two versions of the environment. Read v1 first. v1 shows
each part in its most simple form. v2 uses the same parts for harder tickets.

### v1: learn the parts

1. [The environment](v1/1-environment.md): the prerequisites, the tools and the
   reward functions.
2. [The episode flow](v1/2-episode-flow.md): how a client, the server and the
   environment work one ticket. This page also gives the two modes of a tool
   call.
3. [The checks](v1/3-checks.md): the tests and `openenv validate`.
4. [The exam](v1/4-exam.md): how to test a model or an agent on 100 tickets.

### v2: a harder environment

1. [The v2 environment](v2/1-environment.md): the levels, the new rules and
   tools, the baselines, and how to make a ticket more difficult.

## Terms

These pages use the terms in this table. Each term has one definition only.

| Term | Definition | Location |
|---|---|---|
| Environment | The order database, the tools and the episode | `refund_desk_v1_env/server/refund_desk_v1_environment.py`, `refund_desk_v2_env/server/refund_desk_v2_environment.py` |
| Prerequisites | The tasks and the answer key that the environment needs. This project makes them with code | `server/tasks.py`, `server/policy.py` |
| Ticket | One customer request for a refund | `make_task()` in `server/tasks.py` |
| Episode | One ticket, from `reset()` to the last step | `RefundDeskV1Environment` |
| Agent | A program, a model or an agent harness that selects the tool calls | `evals/agents/` |
| Exam | The same tickets for each agent, scored with `verified_reward` | `evals/exam.py` |
| Exam spec | The part of an exam that is specific to one environment version: the seeds, the client and the score card | `evals/exams/v1.py`, `evals/exams/v2.py` |
| Tool | A function that the agent can call, for example `lookup_order` | The `@mcp.tool` functions |
| MCP | Model Context Protocol: a standard for tools, with a name, a description and a schema for each tool | FastMCP and OpenEnv |
| Step | One action of the agent. Each tool call is one step | `_finish_step()` |
| Reward function | A function that gives a score to a completed episode | `server/rewards.py` |
| `naive_reward` | A reward function that examines only the reply text | `server/rewards.py` |
| `verified_reward` | A reward function that examines the database changes | `server/rewards.py` |
| Rubric | The OpenEnv class for a reward. The environment applies it at the end of an episode | `VerifiedReward`, `NaiveReward` |
| Server | The web server that runs the environment | `server/app.py` |
| Client | The class that an agent uses to connect to the server | `RefundDeskV1Env`, `RefundDeskV2Env` in `client.py` |
| Level | A v2 difficulty level. Each level adds one type of difficulty to the tickets | `make_task(seed, level)` in v2 `server/tasks.py` |
| Line | One item of a v2 order, with its own price and its own refund | `lines` in a v2 order |
| Trap | A part of a v2 ticket where an agent can make a mistake, for example a coupon | `Task.traps` in v2 `server/tasks.py` |
| Baseline | A scripted agent with a known skill or a known mistake. It shows what each skill is worth | `evals/baselines.py` |

## The parts and how they connect

```mermaid
flowchart LR
    AGENT["agent"] --> CLIENT["client<br/>RefundDeskV1Env"]
    CLIENT <-->|"WebSocket"| SERVER["server<br/>create_app()"]
    SERVER <--> ENV["environment<br/>RefundDeskV1Environment"]
    PRE["prerequisites<br/>tasks.py, policy.py"] --> ENV
    ENV --> RUBRIC["rubric<br/>verified_reward"]
    RUBRIC -->|"score"| SERVER
```

The agent uses the client. The client connects to the server. The server
makes one environment for each client session. At the end of each episode,
the rubric gives the score, and the client receives it.
