---
title: Refund Desk v1 Environment Server
emoji: 🎲
colorFrom: green
colorTo: indigo
sdk: docker
pinned: false
app_port: 8000
base_path: /web
tags:
  - openenv
---

# Refund desk environment, v1

An OpenEnv environment for customer refund tickets. An agent uses 6 MCP tools
on a simulated order database. Then a reward function gives a score to the
result.

The tools are `list_orders`, `lookup_order`, `check_customer`, `issue_refund`,
`escalate` and `reply`. The `reply` tool ends the ticket. An episode has 8
steps maximum.

The refund policy has 5 rules. Apply them in this sequence:

1. If the customer has a fraud flag, escalate the order to a human.
2. If the delivery was more than 30 days ago, deny the refund.
3. If the amount is more than 10000 cents ($100), escalate the order.
4. If the customer opened the item, refund half of the amount.
5. If no rule above applies, refund the full amount.

The reward is `verified_reward`: +1 for a correct result in the database, -1
for a refund that the policy does not allow, and 0 for other results. The
environment subtracts 0.02 for each step.

```python
from refund_desk_v1_env import CallToolAction, RefundDeskV1Env

with RefundDeskV1Env(base_url="http://127.0.0.1:8000").sync() as env:
    start = env.reset(seed=1_000_002)
    result = env.step(CallToolAction(tool_name="list_orders",
                                     arguments={"customer": start.observation.ticket["customer"]}))
```

`reset()` accepts `rules="changed"`. Then the policy denies after 14 days and
escalates above 5000 cents.
