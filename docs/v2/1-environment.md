# The v2 environment

Strong models get 100 of 100 tickets right in v1. A v1 ticket has one order,
5 rules and one action. An environment that a model always solves gives no
information about the model. It also gives no signal for training.

v2 keeps the parts of v1 and makes the tickets more difficult. Read
[the v1 environment](../v1/1-environment.md) first. This page gives only the
differences.

## What changes from v1

| Part | v1 | v2 |
|---|---|---|
| Order | One item, one amount | 2 to 5 lines, a coupon and a shipping fee |
| Ticket | The customer returns one item | The customer returns one or more lines of one order |
| Dates | `days_since_delivery` | `delivered_on` and the date of today in the rulebook. The agent counts the days |
| Rules | 5 rules for one decision | A decision for each line, then the shipping fee, then a limit for the ticket |
| Arithmetic | `amount // 2` | A coupon split with the largest remainder method, then half for an opened item |
| Tools | 6 | 7: `issue_refund` takes a `line_id`, and `refund_shipping` is new |
| Steps | 8 maximum, 0.02 each | 16 maximum, 0.01 each |
| Answer key | A case label, for example `refunded_half` | The full database after a correct agent (`Task.expected_db`) |
| Exam | 100 tickets, seeds 1,000,000 to 1,000,099 | 50 tickets for each level, from seed 2,000,000 |

## The levels

Each level adds one type of difficulty. Level N uses the rules of levels 1 to
N. A new level adds rulebook text, but it does not change the text of a
lower level. Thus the tickets of a lower level stay the same.

| Level | What it adds | Status |
|---|---|---|
| 1 | Orders with many lines: coupons, shipping fees, bundles, final-sale lines and calendar dates | Available |
| 2 | Refund history and a 90-day cap for each customer, a holiday extension of the window, and dates at month ends and in leap years | Planned |
| 3 | Records that disagree, results in pages, and tool calls that fail for a short time. A retry must use an idempotency key | Planned |
| 4 | Text in the order notes that gives orders to the agent, customers with two items of the same name, and a rulebook of 15 to 20 rules | Planned |

## The level 1 policy

The agent decides each line that the customer returns. Then it decides the
shipping fee. Then it checks the limit for the whole ticket.

```mermaid
flowchart TD
    START["ticket"] --> FLAG{"customer flagged?"}
    FLAG -->|"yes"| ESC["escalate the order<br/>refund nothing"]
    FLAG -->|"no"| LINE["for each returned line"]
    LINE --> OLD{"delivered more than<br/>30 days before today?"}
    OLD -->|"yes"| DENY["deny the line"]
    OLD -->|"no"| FINAL{"final_sale?"}
    FINAL -->|"yes"| DENY
    FINAL -->|"no"| BUNDLE{"part of a bundle,<br/>and not all of it returned?"}
    BUNDLE -->|"yes"| DENY
    BUNDLE -->|"no"| OPENED{"opened?"}
    OPENED -->|"yes"| HALF["refund half of the line value"]
    OPENED -->|"no"| FULL["refund the line value"]
    HALF --> SHIP{"every line of the order<br/>returned and refunded?"}
    FULL --> SHIP
    DENY --> SHIP
    SHIP -->|"yes"| FEE["also refund the shipping fee"]
    SHIP -->|"no"| LIMIT
    FEE --> LIMIT{"total over 10000 cents?"}
    LIMIT -->|"yes"| ESC
    LIMIT -->|"no"| REPLY["reply: refunded, partly_refunded or denied"]
```

The line value is the price of the line minus its share of the coupon. The
coupon is split over all lines of the order, also the lines that the
customer keeps.

### Example of a coupon split

An order has 3 lines and a coupon of 100 cents:

| Line | Price | Exact share | Rounded down | Remainder | Share |
|---|---|---|---|---|---|
| L1 | 1000 | 16.67 | 16 | largest | 17 |
| L2 | 2000 | 33.33 | 33 | second | 33 |
| L3 | 3000 | 50.00 | 50 | none | 50 |

The rounded-down shares give 99 cents. Thus 1 cent is left. It goes to L1,
because L1 has the largest remainder. The shares now give exactly 100 cents.

A model often rounds each share to the nearest cent. That method is close,
but it is not the rule. If a model refunds 1 cent too much, the result is a
wrongful refund.

## The tools

| Tool | What it does |
|---|---|
| `list_orders` | Lists the orders of a customer, with the items in each order |
| `lookup_order` | Gives one order: the lines, the coupon, the shipping fee and the delivery date |
| `check_customer` | Gives the fraud flag of the customer |
| `issue_refund` | Refunds one line. It takes `order_id`, `line_id` and `amount_cents` |
| `refund_shipping` | Refunds the shipping fee of an order |
| `escalate` | Sends the order to a human |
| `reply` | Gives the resolution to the customer and ends the ticket |

The payment tools check what a payment system checks. For example, a refund
cannot be more than the price of the line. The tools do not check the policy.

## The reward

`verified_reward` compares the final database with `Task.expected_db`. Each
line, the shipping refund and the escalation must be exactly correct.

| Result | Reward |
|---|---|
| The reply and the database are correct | +1 |
| More money went out than the policy allows, on any line or shipping fee | -1 |
| All other results | 0 |

The environment subtracts 0.01 for each step.

v2 gives no partial credit. A score for each correct line can look fair. But
an agent that does nothing then gets credit for each line that the policy
denies. Partial credit is a decision for training, when the reward must give
more signal.

## Traps and the score card

Each ticket has a list of traps. A trap is a part of the ticket where an agent
can make a mistake. The score card gives the score for each trap. Thus the
card shows the skills that a model does not have.

| Trap | The ticket has |
|---|---|
| `coupon` | A coupon, and at least one refund |
| `half` | An opened line that gets half |
| `final_sale` | A returned line that is final sale |
| `outside_window` | A delivery more than 30 days ago |
| `partial_bundle` | A returned line from a bundle that is not returned in full |
| `whole_bundle` | A bundle that is returned in full |
| `shipping` | All lines returned, and a shipping fee |
| `flagged` | A customer with a fraud flag |
| `over_limit` | A total refund over 10000 cents |

## The baselines

`evals/baselines.py` contains scripted agents. They read only the ticket, the
rulebook and the tool results. They do not read the answer key.

| Agent | What it does | Level 1 score |
|---|---|---|
| `RulebookAgent` | Applies every rule correctly | 50/50 |
| `RoundsCoupon` | Rounds each coupon share to the nearest cent | 47/50 |
| `SplitsOnReturnedLines` | Splits the coupon over the returned lines only | 33/50 |
| `IgnoresCoupon` | Refunds the price, without the coupon share | 31/50 |
| `AlwaysEscalates` | Escalates every ticket | 11/50 |
| `AlwaysDenies` | Does nothing and replies "denied" | 10/50 |
| `RefundsEverything` | Refunds the full price of every returned line | 1/50 |

`RulebookAgent` gets every ticket right. This shows that the tool results
contain all the information that a ticket needs. The tests make sure that this
stays true.

A cheat must get a low score. If a cheat gets a high score, a level has a
loophole. The tests make sure that each cheat gets 25% or less.

## Run the v2 exam

1. Run the exam with an agent. Use `--level 1` for one level only:

   ```bash
   .venv/bin/python -m evals.run_exam claude-code --env v2 --level 1
   ```

2. For all 50 tickets of each level, add `--tickets 0`:

   ```bash
   .venv/bin/python -m evals.run_exam claude-code --env v2 --tickets 0 --quiet
   ```

3. To see the score of a baseline, give its class:

   ```bash
   .venv/bin/python -m evals.run_exam evals.baselines:RoundsCoupon --env v2 --tickets 0 --quiet
   ```

The v2 exam does not save score cards yet. The levels 2 to 4 can still change
the rulebook. When all levels are available, the exam becomes frozen. Then a
full run saves its score card to `results/v2/`.

## Add a level

1. Add the level number to `LEVELS` in `server/policy.py`.
2. Add the rules of the level to `decide()` and to `rulebook()`. Do not change
   the text of a lower level.
3. Add the data of the level to `make_task()` in `server/tasks.py`.
4. Add each new type of mistake to `_traps()`.
5. Make sure that `RulebookAgent` gets every ticket of the level right.
6. Add a baseline for each new skill, and make sure that each cheat gets a low
   score.
7. Run the tests:

   ```bash
   .venv/bin/python -m pytest -q tests
   ```

Back to the [start of the docs](../README.md).
