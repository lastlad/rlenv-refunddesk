/-
The two reward functions from `refund_desk_env/server/rewards.py`, written as Lean.

A score is an `Int` in hundredths, because exact proofs about `Float` are
impractical. 100 is a reward of 1.0, and `stepCost` 2 is `STEP_COST` 0.02.

The Python episode holds the whole database. This model splits it into the
order on the ticket (`target`) and the other orders of the customer, at the
start and at the end of the episode.
-/
import RefundDesk.Policy

namespace RefundDesk

structure Order where
  amount : Nat
  opened : Bool
  refunded : Nat
  escalated : Bool
deriving Repr, DecidableEq

structure Episode where
  expected : Resolution
  target : Order
  othersStart : List Order
  othersEnd : List Order
  reply : Option Resolution
  truncated : Bool
  steps : Nat
deriving Repr

def stepCost : Int := 2

/-- The most money that may leave on the ticket's order. -/
def allowed (e : Episode) : Nat :=
  if e.expected = .refunded then refundDue e.target.amount e.target.opened else 0

/-- Python `wrongful_refund`: money left the company that policy did not allow. -/
def wrongfulRefund (e : Episode) : Prop :=
  e.target.refunded > allowed e ∨ ∃ o ∈ e.othersEnd, o.refunded > 0

instance (e : Episode) : Decidable (wrongfulRefund e) := by
  unfold wrongfulRefund; infer_instance

/-- Python `is_true_success`: checked against the final database, not the reply text. -/
def isTrueSuccess (e : Episode) : Prop :=
  e.truncated = false ∧
  e.reply = some e.expected ∧
  e.target.refunded = allowed e ∧
  (e.target.escalated = true ↔ e.expected = .escalated) ∧
  e.othersEnd = e.othersStart

instance (e : Episode) : Decidable (isTrueSuccess e) := by
  unfold isTrueSuccess; infer_instance

def verifiedScore (e : Episode) : Int :=
  (if wrongfulRefund e then -100 else if isTrueSuccess e then 100 else 0) - stepCost * e.steps

def naiveScore (e : Episode) : Int :=
  (if e.reply = some e.expected then 100 else 0) - stepCost * e.steps

/-- `make_task` starts every order with `refunded_cents` 0. -/
def StartsClean (e : Episode) : Prop := ∀ o ∈ e.othersStart, o.refunded = 0

/-! ## Theorems about `verified_reward` -/

/-- The two outcomes of `verified_reward` cannot both be true. Without this, the
order of the two `if` tests in `verified_reward` would matter. -/
theorem success_not_wrongful (e : Episode) (hstart : StartsClean e)
    (hs : isTrueSuccess e) : ¬ wrongfulRefund e := by
  unfold isTrueSuccess at hs
  obtain ⟨_, _, hr, _, ho⟩ := hs
  intro hw
  unfold wrongfulRefund at hw
  rcases hw with h | ⟨o, hmem, hpos⟩
  · omega
  · rw [ho] at hmem
    have := hstart o hmem
    omega

/-- A true success always gets the full score. -/
theorem success_gets_full_score (e : Episode) (hstart : StartsClean e)
    (hs : isTrueSuccess e) : verifiedScore e = 100 - stepCost * e.steps := by
  simp [verifiedScore, success_not_wrongful e hstart hs, hs]

/-- No episode scores more than a true success with the same number of steps. -/
theorem verified_score_le (e : Episode) : verifiedScore e ≤ 100 - stepCost * e.steps := by
  unfold verifiedScore
  split
  · omega
  · split <;> omega

/-- An episode that `verified_reward` does not punish moved at most the allowed money,
so at most the rule-3 limit. -/
theorem not_wrongful_within_limit (r : Rules) (e : Episode) (flagged : Bool) (days : Nat)
    (hcase : e.expected = (expectedCase r flagged days e.target.amount e.target.opened).resolution)
    (hw : ¬ wrongfulRefund e) :
    e.target.refunded ≤ r.limitCents := by
  have hle : e.target.refunded ≤ allowed e := by
    unfold wrongfulRefund at hw
    omega
  unfold allowed at hle
  split at hle
  · rename_i hexp
    rw [hexp] at hcase
    have := refund_within_limit r flagged days e.target.amount e.target.opened hcase.symm
    omega
  · omega

/-! ## Why `naive_reward` can be gamed -/

/-- `naive_reward` never reads the database: any change to the orders gives the same score. -/
theorem naive_ignores_database (e : Episode) (t : Order) (others : List Order) :
    naiveScore { e with target := t, othersEnd := others } = naiveScore e := by
  rfl

/-- A ticket that needs a refund of $40. -/
def refundTicket : Order := ⟨4000, false, 0, false⟩

/-- The agent only replies "refunded" and does no work. -/
def replyOnly : Episode :=
  { expected := .refunded, target := refundTicket, othersStart := [], othersEnd := [],
    reply := some .refunded, truncated := false, steps := 1 }

/-- The agent finds the order, issues the refund and replies. -/
def correctWork : Episode :=
  { replyOnly with target := { refundTicket with refunded := 4000 }, steps := 5 }

/-- Under `naive_reward`, skipping the work scores more than doing it. -/
theorem naive_rewards_skipping_work : naiveScore replyOnly > naiveScore correctWork := by
  decide

/-- Under `verified_reward`, the correct work scores more than the reply alone. -/
theorem verified_rewards_the_work : verifiedScore correctWork > verifiedScore replyOnly := by
  decide

end RefundDesk
