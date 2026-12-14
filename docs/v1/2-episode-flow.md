# 2. The episode flow

This page shows how one ticket goes from the agent to the environment and
back. It also shows the two modes of a tool call.

## The client and the server

The environment runs in a server. The agent uses a client, and the client
connects to the server through a WebSocket. The server can run on the same
computer, in a Docker container or in a Hugging Face Space. The client code
is the same for each location.

```mermaid
flowchart LR
    subgraph AGENT_SIDE["the program of the agent"]
        A["agent"] <--> C["client<br/>RefundDeskV1Env<br/>client.py"]
    end
    subgraph SERVER_SIDE["the server (can be on a different computer)"]
        S["server<br/>create_app()<br/>server/app.py"] <--> E["environment<br/>one instance for each session"]
    end
    C <-->|"WebSocket /ws"| S
```

The server makes a new environment for each client session. For this reason, 16 agents
can work tickets at the same time (`max_concurrent_envs=16`).

## One episode

```mermaid
sequenceDiagram
    participant A as agent
    participant C as client
    participant S as server
    participant E as environment
    participant R as rubric

    A->>C: reset(seed=1000002)
    C->>S: reset
    S->>E: reset(seed)
    E-->>A: RefundDeskV1Observation:<br/>ticket, rulebook, steps_left = 8
    A->>C: step(ListToolsAction())
    C->>S: list_tools
    S->>E: step_async(ListToolsAction)
    E-->>A: the 6 tools and their schemas (not a step)
    loop each tool call, 8 steps maximum
        A->>C: step(CallToolAction("lookup_order", ...))
        C->>S: call_tool
        S->>E: step_async(CallToolAction)
        Note over E: runs the tool,<br/>then _finish_step():<br/>counts the step,<br/>ends the episode after reply or 8 steps
        E-->>A: CallToolObservation:<br/>result or error, steps_left
    end
    E->>R: at the end: the episode
    R-->>E: the score
    E-->>A: the last observation:<br/>done = true, reward,<br/>true_success, case
```

The agent receives three types of observation:

| Observation | When | Contents |
|---|---|---|
| `RefundDeskV1Observation` | After `reset()` | The ticket (customer and message), the rulebook text, `steps_left` |
| `ListToolsObservation` | After `ListToolsAction` | The name, description and schema of each tool |
| `CallToolObservation` | After each tool call | The result or the error, and `steps_left` in `metadata` |

The last observation also contains `true_success`, `expected`, `case` and
`truncated` in `metadata`. These fields contain the correct answer. The
environment sends them only after the episode ends, for training and logs. An
agent must never read them.

## Why the environment has two step methods

OpenEnv environments have `step()` and `step_async()`. The server calls
`step_async()`. A test or a script that uses the environment without a server
calls `step()`. Both methods must keep the same records. For this reason, both
call `_finish_step()`:

```mermaid
flowchart LR
    SRV["server"] -->|"calls"| SA["step_async()"]
    TEST["test or script,<br/>without a server"] -->|"calls"| ST["step()"]
    SA --> BASE["OpenEnv: runs the tool"]
    ST --> BASE
    BASE --> FIN["_finish_step():<br/>count the step,<br/>end the episode,<br/>apply the rubric"]
```

## Two modes: simulation and production

The client has two methods to call a tool. They are different:

```mermaid
flowchart TB
    AG["agent"] --> STEP["client.step(CallToolAction(...))<br/>SIMULATION"]
    AG --> CALL["client.call_tool(name, ...)<br/>PRODUCTION"]
    STEP -->|"WebSocket /ws"| SA["step_async()"]
    SA --> TOOL["the tool"]
    SA --> FIN["_finish_step():<br/>steps, end of episode, reward"]
    CALL -->|"/mcp"| TOOL
```

| Method | Mode | Counts steps | Gives a reward | Use it for |
|---|---|---|---|---|
| `client.step(CallToolAction(...))` | Simulation | Yes | Yes, at the end of the episode | Training and evaluation |
| `client.call_tool(name, **arguments)` | Production | No | No | A deployed tool server, for example for Claude Desktop |

A training loop must use `step()`. With `call_tool()`, the episode does not
end, and the rubric does not run.

## Run an episode from Python

1. Start the server:

   ```bash
   .venv/bin/python -m refund_desk_v1_env.server.app --port 8000
   ```

2. Run this code in a second terminal:

   ```python
   from refund_desk_v1_env import CallToolAction, RefundDeskV1Env

   with RefundDeskV1Env(base_url="http://127.0.0.1:8000").sync() as env:
       start = env.reset(seed=1_000_002)
       customer = start.observation.ticket["customer"]
       env.step(CallToolAction(tool_name="list_orders", arguments={"customer": customer}))
       last = env.step(CallToolAction(tool_name="reply",
                                      arguments={"resolution": "denied", "message": "no"}))
       print(last.done, last.reward, last.observation.metadata)
   ```

This ticket needs a full refund, so the denial is incorrect. The reward is
0 − 2 × 0.02 = −0.04.

Next: [the checks](3-checks.md).
