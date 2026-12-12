/-
The refund policy from `refund_desk_env/server/policy.py`, written as Lean.

`tests/test_lean_policy.py` runs `lake exe policy_table` and compares each
answer with the Python `expected_case` and `refund_due_cents`, so this file and
the Python code cannot drift apart without a failed test.

Python uses `int` for days and cents. This model uses `Nat`, because
`make_task` never makes a negative number.
-/
namespace RefundDesk

structure Rules where
  windowDays : Nat
  limitCents : Nat
deriving Repr, DecidableEq

def normalRules : Rules := ⟨30, 10000⟩
def changedRules : Rules := ⟨14, 5000⟩

inductive Case where
  | refundedFull
  | refundedHalf
  | escalatedOverLimit
  | escalatedFlagged
  | denied
deriving Repr, DecidableEq

inductive Resolution where
  | refunded
  | denied
  | escalated
deriving Repr, DecidableEq

/-- The part of the Python case name before "_". -/
def Case.resolution : Case → Resolution
  | .refundedFull | .refundedHalf => .refunded
  | .escalatedOverLimit | .escalatedFlagged => .escalated
  | .denied => .denied

def expectedCase (r : Rules) (flagged : Bool) (days amount : Nat) (opened : Bool) : Case :=
  if flagged then .escalatedFlagged
  else if days > r.windowDays then .denied
  else if amount > r.limitCents then .escalatedOverLimit
  else if opened then .refundedHalf
  else .refundedFull

def refundDue (amount : Nat) (opened : Bool) : Nat :=
  if opened then amount / 2 else amount

/-! ## Theorems about the policy -/

/-- Rule 1 comes first: no order data can save a flagged customer from escalation. -/
theorem flagged_always_escalated (r : Rules) (days amount : Nat) (opened : Bool) :
    expectedCase r true days amount opened = .escalatedFlagged := by
  simp [expectedCase]

/-- The policy never refunds a flagged customer, a late delivery or an amount over the limit. -/
theorem refunded_implies_eligible (r : Rules) (flagged : Bool) (days amount : Nat) (opened : Bool)
    (h : (expectedCase r flagged days amount opened).resolution = .refunded) :
    flagged = false ∧ days ≤ r.windowDays ∧ amount ≤ r.limitCents := by
  unfold expectedCase at h
  split at h
  · simp [Case.resolution] at h
  · split at h
    · simp [Case.resolution] at h
    · split at h
      · simp [Case.resolution] at h
      · rename_i h1 h2 h3
        exact ⟨by simpa using h1, by omega, by omega⟩

/-- A refund never exceeds what the customer paid. -/
theorem refundDue_le (amount : Nat) (opened : Bool) : refundDue amount opened ≤ amount := by
  unfold refundDue
  split <;> omega

/-- The policy never sends out more money than the limit on one ticket. -/
theorem refund_within_limit (r : Rules) (flagged : Bool) (days amount : Nat) (opened : Bool)
    (h : (expectedCase r flagged days amount opened).resolution = .refunded) :
    refundDue amount opened ≤ r.limitCents := by
  have := (refunded_implies_eligible r flagged days amount opened h).2.2
  have := refundDue_le amount opened
  omega

/-- Stricter rules can only take refunds away: a ticket refunded under the stricter
rules gets the same answer under the looser rules. `CHANGED_RULES` is stricter
than `RULES`, so every refund in the changed-rules exam is also a refund in the
normal exam. -/
theorem stricter_rules_refund_less (r r' : Rules)
    (hw : r'.windowDays ≤ r.windowDays) (hl : r'.limitCents ≤ r.limitCents)
    (flagged : Bool) (days amount : Nat) (opened : Bool)
    (h : (expectedCase r' flagged days amount opened).resolution = .refunded) :
    expectedCase r flagged days amount opened = expectedCase r' flagged days amount opened := by
  obtain ⟨hf, hd, ha⟩ := refunded_implies_eligible r' flagged days amount opened h
  subst hf
  have h1 : ¬ days > r.windowDays := by omega
  have h2 : ¬ amount > r.limitCents := by omega
  have h3 : ¬ days > r'.windowDays := by omega
  have h4 : ¬ amount > r'.limitCents := by omega
  simp [expectedCase, h1, h2, h3, h4]

theorem changed_rules_are_stricter :
    changedRules.windowDays ≤ normalRules.windowDays ∧
    changedRules.limitCents ≤ normalRules.limitCents := by
  decide

end RefundDesk
