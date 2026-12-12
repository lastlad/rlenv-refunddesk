"""The Lean proofs in lean/ must build, and the Lean policy must agree with the Python policy.

The proofs are about the Lean copy of the policy, so they are only useful if
that copy gives the same answers as policy.py. The test skips when Lean
(`lake`) is not installed.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from refund_desk_env.server.policy import CHANGED_RULES, RULES, expected_case, refund_due_cents

LEAN_DIR = Path(__file__).resolve().parent.parent / "lean"
LAKE = shutil.which("lake") or shutil.which(os.path.expanduser("~/.elan/bin/lake"))
RULE_SETS = {"normal": RULES, "changed": CHANGED_RULES}

pytestmark = pytest.mark.skipif(LAKE is None, reason="Lean is not installed (no lake)")


def lake(*args):
    run = subprocess.run([LAKE, *args], cwd=LEAN_DIR, capture_output=True, text=True, timeout=900)
    assert run.returncode == 0, run.stdout + run.stderr
    return run.stdout + run.stderr


def test_every_proof_builds_without_sorry():
    output = lake("build")
    assert "sorry" not in output, output


def test_the_lean_policy_gives_the_python_answers():
    lines = lake("exe", "policy_table").splitlines()
    assert len(lines) == 2 * 2 * 9 * 12 * 2
    for line in lines:
        rules, flagged, days, amount, opened, case, due = line.split()
        flagged, opened = flagged == "true", opened == "true"
        days, amount = int(days), int(amount)
        assert case == expected_case(flagged, days, amount, opened, RULE_SETS[rules]), line
        order = {"amount_cents": amount, "opened": opened}
        assert int(due) == refund_due_cents(order), line
