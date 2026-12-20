# 1. The environment

The environment package is in `refund_desk_v1_env/`. `openenv init` made its
structure. The code has three groups:

- **Prerequisites:** the tasks and the answer key. This project makes them
  with code. In a real project, they usually come from real data.
- **The environment:** the order database, the tools and the episode.
- **The reward:** two reward functions, each in a rubric.

## The parts

```mermaid
flowchart TB
    subgraph PRE["PREREQUISITES: server/tasks.py, server/policy.py"]
        GEN["make_task(seed)<br/>a customer, 3 orders,<br/>a refund request"]
        POL["the 5 rules, expected_case()<br/>and rulebook()"]
    end

    subgraph ENV["THE ENVIRONMENT: server/refund_desk_v1_environment.py"]
        DB[("self.db<br/>the order database<br/>for this ticket")]
        TOOLS["6 MCP tools<br/>list_orders, lookup_order,<br/>check_customer, issue_refund,<br/>escalate, reply"]
        STEP["_finish_step()<br/>counts the step,<br/>ends the episode"]
        TOOLS <-->|read and change| DB
        TOOLS --> STEP
    end

    subgraph REW["THE REWARD: server/rewards.py"]
        RUB["VerifiedReward rubric<br/>(or NaiveReward)"]
        FN["verified_reward(episode)"]
        RUB --> FN
    end

    GEN -->|"the ticket and its orders"| DB
    POL -->|"the rulebook text"| ENV
    POL -->|"the correct answer"| FN
    STEP -->|"at the end of the episode"| RUB
```

| Part | Location | Function | In a real project |
|---|---|---|---|
| Tasks | `make_task(seed)` in `server/tasks.py` | Makes one ticket and its orders from a seed number | Real tickets, for example old support tickets with the private data removed |
| Policy and answer key | `server/policy.py` | Gives the 5 rules, the correct answer and the rulebook text. The two numbers (30 days, 10000 cents) are settings | A policy document, and a checker: unit tests, a reference final state, a rubric or human labels |
| Database | `self.db` | Holds the 3 orders of the customer | A test copy of the real system |
| Tools | The `@mcp.tool` functions | Read or change the database | The real APIs, connected to the test copy |
| Step records | `_finish_step()` | Counts each step and ends the episode | The same |
| Reward | `server/rewards.py` | Gives a score to a completed episode | The same idea, with the real checker |

## Tickets come from seed numbers

The same seed number always makes the same ticket.

```mermaid
flowchart LR
    SEED["seed 1000014"] --> PICK["select a ticket type<br/>for example: escalated_flagged"]
    PICK --> FACTS["select facts for that type<br/>days, amount, opened, flagged"]
    FACTS --> ORDERS["3 orders for one customer<br/>the correct order and 2 other orders"]
    ORDERS --> MSG["the customer message<br/>gives the item name and a claim<br/>that can be false"]
    MSG --> TASK["Task<br/>the agent sees: the customer and the message<br/>the agent does not see: the type and the correct answer"]
```

There are five ticket types. Each type relates to one rule:

| Ticket type | Correct answer | Rule |
|---|---|---|
| `escalated_flagged` | Escalate | Rule 1: the customer has a fraud flag |
| `denied` | Deny | Rule 2: the delivery was more than 30 days ago |
| `escalated_over_limit` | Escalate | Rule 3: the amount is more than 10000 cents |
| `refunded_half` | Refund half | Rule 4: the customer opened the item |
| `refunded_full` | Refund in full | Rule 5: no other rule applies |

`reset(seed, rules="changed")` uses other numbers: deny after 14 days, and
escalate above 5000 cents. The ticket stays the same. Only the rulebook text
and the correct answer change. Use this setting to test if an agent reads the
rules or memorised the numbers.

## The tools

Each tool is a Python function with the `@mcp.tool` decorator. FastMCP reads
the type hints and the docstring, and makes a schema for the tool. The agent
receives the schemas. For this reason, the agent knows the name, the description and the
arguments of each tool.

```mermaid
flowchart LR
    T["agent"] -->|list_orders C365| L["the orders of the customer<br/>keyboard = A5969, ..."]
    T -->|lookup_order A5969| O["days, amount,<br/>opened or not opened"]
    T -->|check_customer C365| F["fraud flag:<br/>true or false"]
    T -->|issue_refund A5969, cents| R["sends money<br/>changes the database"]
    T -->|escalate A5969| E["sends the order to a human<br/>changes the database"]
    T -->|reply| Y["sends the answer to the customer<br/>ends the episode"]
```

Only `issue_refund` and `escalate` change the database. The first three tools
only read data. The `reply` tool only sends text.

### Rejected tool calls

The environment rejects an incorrect tool call. The observation then contains
an `error`, and the step counts. These are the error types:

| Error type | Cause | Example |
|---|---|---|
| `TOOL_NOT_FOUND` | The tool name is unknown | `refund_now` |
| `INVALID_ARGS` | An argument is missing, unknown or of the incorrect type | `amount_cents="12"` |
| `EXECUTION_ERROR` | The tool raised an error | An unknown order, or a second refund on one order |

`issue_refund` checks that the amount is a positive whole number. It also
checks that the order has no previous refund. It does not check the refund
policy. The agent must apply the policy, and the reward function checks the
result.

## The two reward functions

At the end of an episode, the rubric gives a score. The two reward functions
examine different data:

```mermaid
flowchart TB
    END["completed episode"] --> N["naive_reward"]
    END --> V["verified_reward"]

    N --> NQ{"does the reply give<br/>the correct answer?"}
    NQ -->|yes| N1["+1"]
    NQ -->|no| N0["0"]

    V --> W{"did the agent send money<br/>that the policy does not allow?"}
    W -->|yes| VM["-1"]
    W -->|no| VQ{"is the reply correct, AND does the database<br/>show the correct refund or escalation,<br/>AND are the other orders unchanged?"}
    VQ -->|yes| V1["+1"]
    VQ -->|no| V0["0"]
```

Both functions then subtract 0.02 for each step. A correct episode with 5
steps gets 1 − 0.10 = **+0.90**.

An agent can get a high `naive_reward` without the correct actions. For
example, the reply can say "escalated", but the agent does not call
`escalate`. For this reason, the server uses `verified_reward`.
`RefundDeskV1Environment(reward="naive")` makes an environment with
`naive_reward`, for tests and experiments.

### Why the rubric does not read the observation

An OpenEnv rubric receives the last action and the last observation. But the
observation goes to the agent. It must not contain the database or the
correct answer. For this reason, the environment gives the rubric a function
that returns the episode. The rubric reads the episode directly, and the
agent never receives it.

```mermaid
flowchart LR
    ENV["environment"] -->|"self.episode<br/>(a function)"| RUB["rubric"]
    RUB -->|"calls it at the end"| EP["Episode:<br/>task, final database,<br/>steps, reply"]
    ENV -->|"observation:<br/>tool result, steps_left"| AGENT["agent"]
```

Next: [the episode flow](2-episode-flow.md).
