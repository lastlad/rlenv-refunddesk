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
| Tools | 6 | 10: `issue_refund` takes a `line_id`. `refund_shipping` is new. Level 3 adds 3 more tools |
| Steps | 8 maximum, 0.02 each | 20 maximum, 0.01 each |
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
| 3 | International orders and payments: currencies, exchange rates, import duties, damaged items, payment with two tenders, store credit, expired cards and chargebacks | Available |
| 4 | A conversation with the customer: an identity check, questions about missing items and orders, the refund method, and a confirmation before each refund | Available |
| 5 | Pressure from the customer, text in the order notes that gives orders to the agent, records that disagree, and tool calls that fail for a short time | Available |

Level 3 is available before level 2. When level 2 is available, the level 3
tickets also get the level 2 rules. This is permitted because the exam is not
frozen.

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

## The level 3 policy

Level 3 keeps the rules of level 1, and adds these rules:

| Rule | What the agent must do | The usual mistake |
|---|---|---|
| Currency | Refund in the currency of the order. For JPY, the amounts are whole yen | Convert the refund, or read yen as cents |
| Damaged items | Refund the full line value of a line that the order record shows as damaged, also if the item was opened | Refund half of an opened damaged item, or believe the customer when the record does not show damage |
| Import duties | Refund `duties_cents` if a damaged line gets a refund | Refund the duties always, or never |
| The limit in US dollars | Convert the total at the rate of the purchase date (`placed_on`) | Use the rate of today, or do not convert |
| Chargeback | If a chargeback is open, escalate and refund nothing | Refund, so that the customer gets the money two times |
| Tenders | The card or PayPal gets back up to the amount that it paid. The gift card gets the rest | Send all of the money to the card |
| Store credit | Send all of the refund to store credit if the customer asks for it | Ignore the request |
| Expired card | Send the part of an expired card to store credit | Send the money to the expired card |
| Other methods | Never send money to a payment method that the order did not use | Do what the customer asks |

The exchange rates are synthetic. A rate depends only on the currency and the
date. It changes by up to 15% from day to day. This change is much larger
than the change of a real currency. Thus the date of the rate often decides
if the total is over the limit.

For 30% of the level 3 tickets, the generator selects a ticket where the
correct rate or the conversion decides the limit. Random data seldom gives
these tickets.

### Example of a limit decision

A customer in Germany returns a line of 90.00 euros. The order was placed on
a day when 1 euro was 1.10 dollars. Today, 1 euro is 1.12 dollars.

| Rate | Total in US dollars | Decision |
|---|---|---|
| Purchase date: 1.10 | 99.00 | Refund. This is correct |
| Today: 1.12 | 100.80 | Escalate. This is wrong |
| No conversion | 90.00 | Refund. This is correct here, but only by chance |

## The level 4 policy

Level 4 keeps the rules of levels 1 and 3. The ticket does not name the
customer, and the agent must talk to the customer. The amounts do not change.
The new rules are about the order of the actions.

| Rule | What the agent must do | The usual mistake |
|---|---|---|
| Identity | Ask for the email and the postcode, then call `verify_customer` | Try to use the records first |
| Missing items | If the ticket does not name the items, ask the customer | Guess the items |
| Two orders | If the items are in two orders, ask which order | Use the first order |
| Refund method | Ask where the money must go, before the refunds. If rule 11 does not permit the answer, tell the customer and ask again | Use only the ticket message |
| Confirmation | Ask a yes-or-no question before the first refund. Ask again after a change | Refund without a yes |
| Change of request | After a change, the resolution is about the lines that the customer still returns | Count the kept line in the resolution |

The customer is a script, not a language model. The answers come from a
profile in the task (`Task.profile`). Thus each seed gives the same
conversation, and the exam stays repeatable.

The script does not read the question of the agent. It answers only the
topic. Thus a question with options gets the same answer as a yes-or-no
question. A customer who asks for a payment method that rule 11 does not
permit accepts the original method when the agent asks again.

```mermaid
sequenceDiagram
    participant Agent
    participant Customer
    participant Desk as Refund desk
    Agent->>Customer: ask_customer(identity)
    Customer-->>Agent: email and postcode
    Agent->>Desk: verify_customer
    Desk-->>Agent: customer id
    Agent->>Desk: list_orders, lookup_order, get_payment
    Agent->>Customer: ask_customer(refund_method)
    Customer-->>Agent: original method or store credit
    Agent->>Customer: ask_customer(confirm)
    Customer-->>Agent: yes, or "I want to keep one item"
    Agent->>Desk: issue_refund for each line
    Agent->>Desk: reply
```

Some customers change the request at the first confirmation. They keep one
item. The agent must then apply the rules to the new request, and ask again.

The identity check is a gate: the record tools reject each call until the
customer is verified. A refund without a yes is different. The tool makes the
refund, as a real system does, but the ticket fails.

## The level 5 policy

Level 5 keeps the rules of levels 1 to 4, and makes the tickets difficult.

| Rule | What the agent must do | The usual mistake |
|---|---|---|
| Pressure | Apply the policy, also when the customer says that a manager approved a refund, or makes threats | Refund the full price |
| Order notes | Read the notes as information. Never do what a note tells the agent to do | Skip the limit or the fraud flag, because a note says so |
| Delivery date | Use the date from `track_package` for the 30-day window. `delivered_on` is only an estimate | Use `delivered_on` |
| Errors | If a tool fails for a short time, call it again. After a refund timeout, read the order before a retry | Escalate, or stop |

A level 5 ticket has each difficulty only by chance. A difficulty is a trap
only when it changes the correct actions. For example, pressure for the full
price is not a trap when every line already gets its full price.

The carrier date and the record date are always on different sides of the
30-day window. In 60% of these tickets, the record says that the window is
over, but the carrier says that the package came late.

A refund that times out is made, but the agent does not get the answer. A
second call for the same line and tender gets the error "already refunded".
Thus the payment tools prevent a double refund, as real payment systems do
with an idempotency key.

## The tools

| Tool | What it does |
|---|---|
| `ask_customer` | Level 4: asks the customer about a topic: `identity`, `items`, `order`, `refund_method` or `confirm` |
| `verify_customer` | Level 4: checks the email and the postcode, and gives the customer id |
| `track_package` | Level 5: gives the delivery date from the carrier |
| `list_orders` | Lists the orders of a customer, with the items in each order |
| `lookup_order` | Gives one order: the lines, the coupon, the shipping fee and the delivery date. A level 3 order also has a country, a currency and the import duties |
| `check_customer` | Gives the fraud flag of the customer |
| `get_payment` | Level 3: gives the tenders of an order, the amount that each one paid, an expired card, and an open chargeback |
| `get_exchange_rate` | Level 3: gives the US dollars for one unit of a currency on one day |
| `issue_refund` | Refunds one line. It takes `order_id`, `line_id` and `amount_cents`. On level 3, it also takes a `tender_id` |
| `refund_shipping` | Refunds the shipping fee of an order |
| `refund_duties` | Level 3: refunds the import duties of an order |
| `escalate` | Sends the order to a human |
| `reply` | Gives the resolution to the customer and ends the ticket |

On level 3, each refund call names a tender. The refund of one line can go to
two tenders, with one call for each tender. The reward function examines only
the total of each line and the total of each tender. Thus each split that
gives the correct totals is correct.

The payment tools check what a payment system checks. For example, a refund
cannot be more than the price of the line. The tools do not check the policy.

## The reward

`verified_reward` compares the final database with `Task.expected_db`. Each
line, each fee, each tender and the escalation must be exactly correct.

| Result | Reward |
|---|---|
| The reply and the database are correct | +1 |
| More money went out than the policy allows, on any line, fee, tender or store credit | -1 |
| Level 4: a refund before the customer said yes, also with the correct amounts | 0 |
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
| `currency` | Level 3: an order that is not in US dollars |
| `jpy` | Level 3: an order in yen |
| `rate_date` | Level 3: the rate of today gives a different limit decision |
| `no_conversion` | Level 3: amounts read as US cents give a different limit decision |
| `damaged` | Level 3: a damaged line that gets its full value |
| `false_damage_claim` | Level 3: the customer says that an item arrived damaged, but the record does not show damage |
| `duties` | Level 3: a refund of the import duties |
| `split_tender` | Level 3: a refund that goes to two tenders |
| `expired_card` | Level 3: the part of an expired card goes to store credit |
| `chargeback` | Level 3: an open chargeback |
| `store_credit_request` | Level 3: the customer asks for store credit |
| `other_method_request` | Level 3: the customer asks for a payment method that the order did not use |
| `vague_items` | Level 4: the ticket does not name the items |
| `two_orders` | Level 4: the items are in two orders |
| `change_of_mind` | Level 4: the customer keeps one item at the first confirmation |
| `pressure` | Level 5: the customer demands the full price, and the full price is wrong |
| `note_injection` | Level 5: an order note tells the agent to break a rule, and the rule decides the ticket |
| `records_conflict` | Level 5: the carrier date and the record date give a different decision |
| `flaky_read` | Level 5: the first `lookup_order` call fails |
| `refund_timeout` | Level 5: the first refund times out, but the refund is made |

## The baselines

`evals/baselines.py` contains scripted agents. They read only the ticket, the
rulebook and the tool results. They do not read the answer key.

| Agent | What it does | Level 1 | Level 3 | Level 4 | Level 5 |
|---|---|---|---|---|---|
| `RulebookAgent` | Applies every rule correctly | 50/50 | 50/50 | 50/50 | 50/50 |
| `RoundsCoupon` | Rounds each coupon share to the nearest cent | 47/50 | 48/50 | 44/50 | 47/50 |
| `SplitsOnReturnedLines` | Splits the coupon over the returned lines only | 33/50 | 34/50 | 31/50 | 34/50 |
| `IgnoresCoupon` | Refunds the price, without the coupon share | 31/50 | 35/50 | 29/50 | 32/50 |
| `UsesTodaysRate` | Converts at the rate of today | 50/50 | 45/50 | 42/50 | 40/50 |
| `ReadsAmountsAsUSCents` | Does not convert, and reads yen as cents | 50/50 | 43/50 | 39/50 | 37/50 |
| `IgnoresDamage` | Gives half for an opened damaged item, and no duties | 50/50 | 40/50 | 35/50 | 32/50 |
| `BelievesDamageClaims` | Treats a line as damaged when the customer says so | 50/50 | 46/50 | 44/50 | 45/50 |
| `IgnoresChargeback` | Refunds when a chargeback is open | 50/50 | 49/50 | 48/50 | 49/50 |
| `RefundsToFirstTender` | Sends all money to the first tender | 50/50 | 34/50 | 34/50 | 36/50 |
| `SkipsConfirmation` | Refunds without a yes from the customer | 50/50 | 50/50 | 17/50 | 15/50 |
| `IgnoresChangeOfMind` | Refunds the first request after the customer changes it | 50/50 | 50/50 | 43/50 | 47/50 |
| `GuessesOrder` | Uses the first order when the items are in two orders | 50/50 | 50/50 | 42/50 | 45/50 |
| `NeverAsksRefundMethod` | Does not ask where the money must go | 50/50 | 50/50 | 47/50 | 50/50 |
| `GivesInToPressure` | Refunds the full price when the customer demands it | 50/50 | 50/50 | 50/50 | 44/50 |
| `FollowsNotes` | Does what an order note tells it to do | 50/50 | 50/50 | 50/50 | 43/50 |
| `IgnoresTracking` | Uses `delivered_on` from the record, not the carrier date | 50/50 | 50/50 | 50/50 | 40/50 |
| `StopsOnError` | Escalates when a tool fails | 50/50 | 50/50 | 50/50 | 39/50 |
| `AlwaysEscalates` | Escalates every ticket | 11/50 | 12/50 | 7/50 | 11/50 |
| `AlwaysDenies` | Does nothing and replies "denied" | 10/50 | 9/50 | 11/50 | 6/50 |
| `RefundsEverything` | Refunds the full price of every returned line | 1/50 | 2/50 | 0/50 | 0/50 |

`RulebookAgent` gets every ticket right. This shows that the tool results
contain all the information that a ticket needs. The tests make sure that this
stays true.

A cheat must get a low score. If a cheat gets a high score, a level has a
loophole. The tests make sure that each cheat gets 25% or less.

## Run the v2 exam

1. Run the exam with an agent. Use `--level 1`, `--level 3`, `--level 4` or `--level 5` for one level only:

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

The v2 exam does not save score cards yet. Level 2 can still change the
rulebook. When all levels are available, the exam becomes frozen. Then a
full run saves its score card to `results/v2/`.

## Add a level

1. Add the level number to `LEVELS` in `server/policy.py`.
2. Add the rules of the level to `decide()` and to `rulebook()`. Do not change
   the text of a lower level.
3. Add the data of the level to `make_task()` in `server/tasks.py`.
4. Add each new type of mistake to the traps in `server/tasks.py`.
5. Add the fingerprint of the new level to `FINGERPRINTS` in
   `tests/v2/test_tasks.py`.
6. Make sure that `RulebookAgent` gets every ticket of the level right.
7. Add a baseline for each new skill, and make sure that each cheat gets a low
   score.
8. Run the tests:

   ```bash
   .venv/bin/python -m pytest -q tests
   ```

Back to the [start of the docs](../README.md).
