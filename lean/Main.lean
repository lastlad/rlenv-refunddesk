/-
Prints the Lean policy for a grid of boundary values, one line for each input:
`rules flagged days amount opened case refund_due`.
`tests/test_lean_policy.py` compares each line with the Python policy.
-/
import RefundDesk

open RefundDesk

def RefundDesk.Case.pythonName : Case → String
  | .refundedFull => "refunded_full"
  | .refundedHalf => "refunded_half"
  | .escalatedOverLimit => "escalated_over_limit"
  | .escalatedFlagged => "escalated_flagged"
  | .denied => "denied"

def days : List Nat := [0, 1, 13, 14, 15, 29, 30, 31, 90]
def amounts : List Nat := [0, 1, 499, 500, 4999, 5000, 5001, 9999, 10000, 10001, 30000, 30001]

def main : IO Unit := do
  for (name, r) in [("normal", normalRules), ("changed", changedRules)] do
    for flagged in [false, true] do
      for d in days do
        for a in amounts do
          for opened in [false, true] do
            let c := (expectedCase r flagged d a opened).pythonName
            IO.println s!"{name} {flagged} {d} {a} {opened} {c} {refundDue a opened}"
