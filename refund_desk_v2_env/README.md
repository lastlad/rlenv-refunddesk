---
title: Refund Desk v2 Environment Server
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

# Refund desk environment, v2

A harder version of the v1 refund desk. A ticket asks to return one or more
lines of an order. The order can have a coupon, a shipping fee, bundles and
final-sale lines. The agent must decide each line and refund it with its own
tool call.

The tools are `list_orders`, `lookup_order`, `check_customer`, `issue_refund`,
`refund_shipping`, `escalate` and `reply`. The `reply` tool ends the ticket.
An episode has 16 steps maximum.

The tickets come in levels. Only level 1 is available now.

| Level | What it adds |
|---|---|
| 1 | Orders with 2 to 5 lines, a coupon split with the largest remainder method, shipping fees, bundles, final-sale lines and calendar dates |

The reward is `verified_reward`: +1 if the final database is exactly correct,
-1 for a refund that the policy does not allow, and 0 for other results. The
environment subtracts 0.01 for each step.

```python
from refund_desk_v2_env import CallToolAction, RefundDeskV2Env

with RefundDeskV2Env(base_url="http://127.0.0.1:8000").sync() as env:
    start = env.reset(seed=2_000_000, level=1)
    result = env.step(CallToolAction(tool_name="list_orders",
                                     arguments={"customer": start.observation.ticket["customer"]}))
```
