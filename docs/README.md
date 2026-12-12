# How this project works

This project contains an RL environment for customer refund tickets. The
environment uses OpenEnv. An agent uses tools on a simulated order database,
and a reward function gives a score to each ticket that the agent completes.

Read these pages in this sequence:

1. [The environment](1-environment.md): the prerequisites, the tools and the
   reward functions.
2. [The episode flow](2-episode-flow.md): how a client, the server and the
   environment work one ticket. This page also gives the two modes of a tool
   call.
3. [The checks](3-checks.md): the tests and `openenv validate`.
4. [The exam](4-exam.md): how to test a model or an agent on 100 tickets.
5. [The proofs](5-proofs.md): Lean proofs about the policy and the reward
   functions, for all tickets.

## Terms

These pages use the terms in this table. Each term has one definition only.

| Term | Definition | Location |
|---|---|---|
| Environment | The order database, the tools and the episode | `refund_desk_env/server/refund_desk_environment.py` |
| Prerequisites | The tasks and the answer key that the environment needs. This project makes them with code | `server/tasks.py`, `server/policy.py` |
| Ticket | One customer request for a refund | `make_task()` in `server/tasks.py` |
| Episode | One ticket, from `reset()` to the last step | `RefundDeskEnvironment` |
| Agent | A program, a model or an agent harness that selects the tool calls | `evals/agents/` |
| Exam | The same 100 tickets for each agent, scored with `verified_reward` | `evals/exam.py` |
| Tool | A function that the agent can call, for example `lookup_order` | The `@mcp.tool` functions |
| MCP | Model Context Protocol: a standard for tools, with a name, a description and a schema for each tool | FastMCP and OpenEnv |
| Step | One action of the agent. Each tool call is one step | `_finish_step()` |
| Reward function | A function that gives a score to a completed episode | `server/rewards.py` |
| `naive_reward` | A reward function that examines only the reply text | `server/rewards.py` |
| `verified_reward` | A reward function that examines the database changes | `server/rewards.py` |
| Rubric | The OpenEnv class for a reward. The environment applies it at the end of an episode | `VerifiedReward`, `NaiveReward` |
| Server | The web server that runs the environment | `server/app.py` |
| Client | The class that an agent uses to connect to the server | `RefundDeskEnv` in `client.py` |

## The parts and how they connect

```mermaid
flowchart LR
    AGENT["agent"] --> CLIENT["client<br/>RefundDeskEnv"]
    CLIENT <-->|"WebSocket"| SERVER["server<br/>create_app()"]
    SERVER <--> ENV["environment<br/>RefundDeskEnvironment"]
    PRE["prerequisites<br/>tasks.py, policy.py"] --> ENV
    ENV --> RUBRIC["rubric<br/>verified_reward"]
    RUBRIC -->|"score"| SERVER
```

The agent uses the client. The client connects to the server. The server
makes one environment for each client session. At the end of each episode,
the rubric gives the score, and the client receives it.
