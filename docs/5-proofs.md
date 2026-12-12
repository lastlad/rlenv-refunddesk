# 5. The proofs

The tests check the policy and the reward functions on many tickets. A test
cannot check all possible tickets. The `lean/` folder contains proofs that
are true for all tickets. [Lean 4](https://lean-lang.org) checks each proof.

## What the proofs show

The proofs use a Lean copy of `policy.py` and `rewards.py`. A score in Lean is
an integer in hundredths. For example, 100 is a reward of 1.0.

| Theorem | What it shows |
|---|---|
| `flagged_always_escalated` | A flagged customer always gets an escalation, for all order data |
| `refunded_implies_eligible` | The policy refunds only a customer without a flag, a delivery in the window and an amount at or below the limit |
| `refundDue_le` | A refund is never more than the amount that the customer paid |
| `refund_within_limit` | A correct refund is never more than the rule-3 limit |
| `stricter_rules_refund_less` | Stricter rules never add a refund. Each refund under `CHANGED_RULES` is also a refund under `RULES` |
| `success_not_wrongful` | One episode cannot be a true success and a wrongful refund at the same time |
| `success_gets_full_score` | A true success always gets the full score from `verified_reward` |
| `verified_score_le` | No episode gets a higher score than a true success with the same number of steps |
| `not_wrongful_within_limit` | An episode without the −1 penalty sends out no more money than the limit |
| `naive_ignores_database` | `naive_reward` gives the same score for all database states |
| `naive_rewards_skipping_work` | `naive_reward` gives a higher score to a reply without a refund than to the correct work |
| `verified_rewards_the_work` | `verified_reward` gives a higher score to the correct work than to a reply without a refund |

The last three theorems show the flaw in `naive_reward` that
[the environment](1-environment.md) describes.

## How the proofs stay connected to the Python code

A proof about the Lean copy is useful only if the copy agrees with the Python
code. The test `tests/test_lean_policy.py` does these checks:

1. It builds all the proofs. The test fails if a proof is incorrect or uses `sorry`.
2. It runs `lake exe policy_table`. This program prints the Lean answer for 864 inputs at the rule boundaries.
3. It compares each Lean answer with `expected_case` and `refund_due_cents` in Python.

If Lean is not installed, the test skips.

## Install Lean and build the proofs

1. Install `elan`, the Lean version manager. Use the procedure at
   [the Lean install page](https://lean-lang.org/install/).
2. Build the proofs:

   ```bash
   cd lean && lake build
   ```

3. Run the comparison with the Python policy, from the repository root:

   ```bash
   .venv/bin/python -m pytest -q tests/test_lean_policy.py
   ```

If you change a rule in `policy.py`, change `lean/RefundDesk/Policy.lean` also.
Then build the proofs again. A proof that fails shows which property the new
rule breaks.

Back to the [start of the docs](README.md).
