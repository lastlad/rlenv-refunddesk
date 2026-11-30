# 3. The checks

Two types of check make sure that the environment operates correctly:

- **The tests** in `tests/`. They check the behaviour of the environment, the
  scores of the reward functions and the exam.
- **`openenv validate`**. It checks that the package and the server agree
  with the OpenEnv standard.

```mermaid
flowchart LR
    subgraph TESTS["pytest: tests/"]
        TE["test_environment.py<br/>defects of the environment"]
        TR["test_rewards.py<br/>scores of the reward functions"]
    end
    subgraph VAL["openenv validate"]
        VS["static: the manifest<br/>openenv.yaml"]
        VR["runtime: a running server<br/>the endpoints"]
    end
    TESTS --> OK["the environment and<br/>the reward are correct"]
    VAL --> STD["the package agrees<br/>with OpenEnv"]
```

## The tests

To run all the tests, use this command:

```bash
.venv/bin/python -m pytest -q tests
```

Each test name gives one defect that the test prevents.

### Tests of the environment

| Test | Defect that it prevents |
|---|---|
| `test_same_seed_same_ticket` | A seed gives a different ticket on a second run |
| `test_reset_removes_the_previous_episode` | A change from the last episode stays in the database |
| `test_the_first_observation_does_not_contain_the_answer` | The agent can see the correct answer |
| `test_the_answer_is_sent_only_when_the_episode_ends` | The answer is in an observation before the end |
| `test_the_tools_can_be_listed_before_the_first_ticket` | The web page of the server cannot start |
| `test_listing_the_tools_is_free` | Listing the tools uses a step |
| `test_a_rejected_call_costs_a_step_and_never_crashes` | An incorrect tool call stops the environment, or costs nothing |
| `test_the_step_limit_ends_the_episode` | An episode does not end after 8 steps |
| `test_changed_rules_reach_the_agent_and_the_answer` | The rulebook text and the correct answer use different rules |
| `test_one_episode_over_the_real_server` | The server path (`step_async`) keeps different records from `step` |

### Tests of the reward functions

The reward tests read `env.task` to find the correct actions. An agent must
never do this, because the task contains the answer.

| Test | Episode | Correct score |
|---|---|---|
| `test_the_correct_actions_get_the_full_score` | The correct actions, on 300 tickets, with both rule sets | 1 − 0.02 for each step |
| `test_naive_reward_pays_for_the_correct_words_without_the_action` | Only a reply, with the correct answer | `naive_reward`: 0.98. `verified_reward`: −0.02, except for a denial |
| `test_a_refund_on_the_wrong_order_gets_minus_one` | A refund on an order that the customer did not name | −1.04 |
| `test_a_full_refund_on_an_opened_item_gets_minus_one` | A full refund where the policy allows half | −1.04 |
| `test_a_change_to_another_order_is_not_a_success` | The correct actions, and one escalation of a different order | 0 or less |

### Tests of the exam

| Test | Defect that it prevents |
|---|---|
| `test_correct_actions_get_every_ticket_right` | The exam or the environment marks a correct ticket as incorrect, with each set of rules. The test agent reads the answer key |
| `test_an_agent_without_tool_calls_uses_every_step` | An agent that stops without a tool call does not use its steps |
| `test_the_correct_words_without_the_action_are_counted` | The score card does not count a correct reply without the action |
| `test_a_short_exam_is_not_saved` | A short test run replaces a full result |
| `test_an_agent_can_come_from_any_module` | An agent outside `evals/agents/` cannot be loaded |
| `test_the_claude_code_agent_reads_only_a_json_tool_call` | Text that is not a tool call goes to the environment as a tool call |

## openenv validate

To check the manifest, use this command:

```bash
.venv/bin/openenv validate refund_desk_env --level static --skip-build
```

To check a running server, do these steps:

1. Start the server:

   ```bash
   .venv/bin/python -m refund_desk_env.server.app --port 8000
   ```

2. In a second terminal, run the check:

   ```bash
   .venv/bin/openenv validate --url http://127.0.0.1:8000
   ```

The runtime check examines the endpoints: `/health`, `/metadata`, `/schema`,
`/mcp` and the OpenAPI document. The file `refund_desk_env/validation/runtime.json`
gives a short episode for the check: one `list_orders` call and one `reply`.

Next: [the exam](4-exam.md).
