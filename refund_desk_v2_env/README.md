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

The tools are `ask_customer`, `verify_customer`, `list_orders`,
`lookup_order`, `track_package`, `check_customer`, `get_payment`,
`get_exchange_rate`, `issue_refund`, `refund_shipping`, `refund_duties`,
`escalate` and `reply`. The `reply` tool ends the ticket. An episode has 20
steps maximum, 30 on level 4 and 36 on level 5.

The tickets come in levels. The levels 1, 3, 4 and 5 are available now.

| Level | What it adds |
|---|---|
| 1 | Orders with 2 to 5 lines, a coupon split with the largest remainder method, shipping fees, bundles, final-sale lines and calendar dates |
| 3 | International orders and payments: currencies, synthetic exchange rates, import duties, damaged items, two tenders, store credit, expired cards and chargebacks |
| 4 | A conversation with a scripted customer: an identity check, questions about missing details, and a confirmation before each refund |
| 5 | Pressure from the customer, instructions in order notes, a delivery date that the carrier contradicts, and tools that fail for a short time |

The reward is `verified_reward`. It gives +1 if the final database is exactly
correct, and -1 for a refund that the policy does not allow. It gives 0 for
other results. The environment subtracts 0.01 for each step.

```python
from refund_desk_v2_env import CallToolAction, RefundDeskV2Env

with RefundDeskV2Env(base_url="http://127.0.0.1:8000").sync() as env:
    start = env.reset(seed=2_000_000, level=1)
    result = env.step(CallToolAction(tool_name="list_orders",
                                     arguments={"customer": start.observation.ticket["customer"]}))
```
