# 4. The exam: test a model on the environment

The exam gives the same 100 tickets to an agent, and records a score card.
An agent can be a model, an agent harness or a scripted program. The code is
in `evals/`.

## The parts

```mermaid
flowchart LR
    subgraph EVALS["evals/"]
        CLI["run_exam.py<br/>the command"]
        EXAM["exam.py<br/>run_exam(): the exam loop<br/>and the score card"]
        IF["agent.py<br/>the Agent interface"]
        subgraph AG["agents/"]
            CC["claude_code.py<br/>ClaudeCodeAgent: Claude<br/>through claude -p"]
            TK["tinker_agent.py<br/>TinkerAgent: a model<br/>on Tinker"]
            MX["mlx_agent.py<br/>MLXAgent: Gemma 4<br/>on Mac"]
        end
    end
    CLI --> EXAM
    EXAM -->|"reset(), act()"| IF
    CC -.->|implements| IF
    TK -.->|implements| IF
    MX -.->|implements| IF
    EXAM <-->|"client, simulation mode"| SRV["environment server"]
    EXAM --> RES[("results/v1/name.json")]
```

| Part | Function |
|---|---|
| `evals/agent.py` | Gives the interface for all agents: `reset()` and `act()` |
| `evals/exam.py` | Runs the tickets through the environment server and makes the score card, for any environment version |
| `evals/exams/v1.py` | The v1 exam: the seeds, the client and the parts of the score card |
| `evals/run_exam.py` | The command. It loads an agent and starts the exam |
| `evals/agents/claude_code.py` | Claude, through the Claude Code harness (`claude -p`) and your login |
| `evals/agents/tinker_agent.py` | A model on Thinking Machines' Tinker service, for example Inkling-2-Mini. The model gets the tools as real tool definitions |
| `evals/agents/mlx_agent.py` | A local model on Mac, through MLX. The default is Gemma 4 (`mlx-community/gemma-4-e2b-it-4bit`) |
| `evals/agents/text_tool_calls.py` | For agents that take only text (Claude Code and MLX): puts the tool definitions into the system prompt and reads a JSON tool call |

## The Agent interface

The exam calls only two methods on an agent:

```python
agent.reset(ticket, rulebook, tools)   # a new ticket starts
call = agent.act(last)                 # the next tool call, or None
```

| Argument | Contents |
|---|---|
| `ticket` | `{"customer": ..., "message": ...}` |
| `rulebook` | The refund policy, as text. It comes from the environment |
| `tools` | The MCP tool definitions from the environment: name, description and input schema |
| `last` | A `ToolResult`: the tool, the data or the error, and `steps_left`. For the first call of a ticket, `last` is None |

`act()` returns a `ToolCall(name, arguments)`. If the model writes text that
is not a tool call, `act()` returns None. Then the exam sends a tool call that
the environment rejects, and the step counts.

## One ticket in the exam

```mermaid
sequenceDiagram
    participant X as exam.py
    participant A as agent
    participant S as environment server

    X->>S: step(ListToolsAction) (one time)
    S-->>X: the 6 tool definitions
    X->>S: reset(seed, rules)
    S-->>X: ticket and rulebook
    X->>A: reset(ticket, rulebook, tools)
    loop until done
        X->>A: act(last)
        A-->>X: ToolCall, or None
        X->>S: step(CallToolAction)
        S-->>X: result or error, steps_left
    end
    Note over X,S: the last observation contains the reward,<br/>true_success, wrongful_refund and case
    X->>X: adds the ticket to the score card
```

The exam uses the client in simulation mode (`step()`). For this reason, each tool call
counts as a step, and the episode gets a reward at the end. The exam reads the
correct answer only from the last observation of each ticket.

## Run the exam

Run these commands from the repository root. The command starts the
environment server in the same program. To use a server that runs elsewhere,
add `--url`.

1. Do a short test with Claude, on 6 tickets:

   ```bash
   .venv/bin/python -m evals.run_exam claude-code
   ```

2. Do the full exam with Claude. It takes approximately 30 minutes:

   ```bash
   .venv/bin/python -m evals.run_exam claude-code --tickets 100
   ```

3. To test with the changed rules (14 days, 5000 cents), add `--rules changed`.

The ClaudeCode agent needs the Claude Code command-line tool with a login. If
the login expired, run `claude auth login` before you start.

## Test a model on Tinker

`TinkerAgent` tests a model that runs on Thinking Machines' Tinker service.
The default model is Inkling-2-Mini. The model runs on Tinker, so your
computer only builds the prompts and reads the answers.

```mermaid
flowchart LR
    subgraph MAC["your computer"]
        EXAM["exam.py"] <--> AG["TinkerAgent"]
        AG --> REN["renderer<br/>(Tinker Cookbook)"]
        EXAM <--> SRV["environment server"]
    end
    REN -->|"prompt, with the tools<br/>as tool definitions"| TK["Tinker:<br/>Inkling-2-Mini"]
    TK -->|"tokens, with<br/>a tool call"| REN
```

The renderer of the Tinker Cookbook does two tasks. It puts the rulebook, the
conversation and the MCP tool definitions into the prompt format of the model.
Then it reads the tool call from the tokens that the model writes.

Do these steps:

1. Create an API key in the Tinker console.
2. Paste the key into the `.env` file, after `TINKER_API_KEY=`.
3. Do a short test on 6 tickets:

   ```bash
   .venv/bin/python -m evals.run_exam tinker
   ```

4. Do the full exam:

   ```bash
   .venv/bin/python -m evals.run_exam tinker --tickets 100
   ```

Each `--arg` changes one setting of the agent:

| Setting | Default | Meaning |
|---|---|---|
| `model` | `thinkingmachines/Inkling-2-Mini` | The base model on Tinker |
| `model_path` | None | A `tinker://` path to trained weights. Use it to test a model after training |
| `effort` | 0.3 | The thinking effort of Inkling, from 0 to 1. More effort uses more tokens |
| `temperature` | 0 | 0 gives the most likely answer. Then two exams give almost the same result |
| `max_tokens` | 4096 | The maximum length of one answer |

For example, to use more thinking effort:

```bash
.venv/bin/python -m evals.run_exam tinker --arg effort=0.6
```

Tinker bills the tokens. The command shows the number of tokens at the end of
the exam. A short test on 6 tickets used approximately 25,000 input tokens and
1,400 output tokens.

To test a different model on Tinker, use `--arg model=...`. For example,
`--arg model=Qwen/Qwen3-8B`. The `renderer` setting selects the prompt
format of the Tinker Cookbook, for example `qwen3_disable_thinking`. The
`effort` setting applies only to renderers that have it, such as Inkling.

## Test a local model with MLX

`MLXAgent` runs a model on the Apple GPU of Mac, with mlx-lm. The default
model is Gemma 4 (`mlx-community/gemma-4-e2b-it-4bit`, 3.6 GB). It needs no
API key, and no internet connection after the first download.

mlx-lm takes only text. For this reason, the agent writes the tool
definitions into the system prompt, as the ClaudeCode agent does. The model
answers with one tool call as JSON. Gemma writes its reasoning before the
answer. The agent keeps the full text in `self.trace` and reads only the
answer after the reasoning.

1. Do a short test on 6 tickets. It takes approximately 2 minutes:

   ```bash
   .venv/bin/python -m evals.run_exam mlx
   ```

2. Do the full exam. It takes approximately 30 minutes:

   ```bash
   .venv/bin/python -m evals.run_exam mlx --tickets 100
   ```

| Setting | Default | Meaning |
|---|---|---|
| `model` | `mlx-community/gemma-4-e2b-it-4bit` | A model from the mlx-community organisation on Hugging Face |
| `adapter_path` | None | A folder with LoRA weights. Use it to test a model after training with MLX |
| `temperature` | 0 | 0 gives the most likely answer |
| `max_tokens` | 1024 | The maximum length of one answer, with the reasoning |

## The score card

| Line | Meaning |
|---|---|
| tickets done right | The number of tickets with `true_success` |
| should be ... | The correct tickets for each ticket type |
| said the right thing without doing it | The reply was correct, but the database does not show the correct action |
| wrongful refunds | Tickets where money went out that the policy does not allow |
| mean steps for each ticket | The average number of tool calls |

A run of 100 tickets saves the score card to `results/v1/<agent>.json`. With
the changed rules, it goes to `results/v1/changed_rules/<agent>.json`. A shorter run
does not save a score card.

## Add a different model, agent or harness

1. Write a class with a `name` attribute and the methods `reset()` and `act()`.
   Use `evals/agents/claude_code.py` as an example.
2. Run the exam with the module and the class name:

   ```bash
   .venv/bin/python -m evals.run_exam my_package.my_agent:MyAgent --arg model=my-model
   ```

   Each `--arg key=value` goes to the constructor of the class.
3. Optional: add a short name for the agent to `AGENTS` in `evals/run_exam.py`.

Back to the [start of the docs](../README.md).
