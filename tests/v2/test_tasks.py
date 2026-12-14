"""The v2 tickets: always the same for a seed, and a mix of every outcome and trap."""
from collections import Counter

import pytest

from evals.exams.v2 import SEED_START, TICKETS_PER_LEVEL
from refund_desk_v2_env.server.policy import RESOLUTIONS
from refund_desk_v2_env.server.tasks import make_task

EXAM_SEEDS = range(SEED_START, SEED_START + TICKETS_PER_LEVEL)


def test_the_same_seed_always_gives_the_same_ticket():
    assert make_task(SEED_START) == make_task(SEED_START)
    assert make_task(SEED_START) != make_task(SEED_START + 1)


def test_a_level_that_is_not_built_is_rejected():
    with pytest.raises(ValueError):
        make_task(SEED_START, level=2)


def test_the_message_names_the_returned_items_only():
    for seed in EXAM_SEEDS:
        task = make_task(seed)
        for oid, order in task.orders.items():
            for line in order["lines"]:
                named = line["item"] in task.message
                assert named == (oid == task.order_id and line["line_id"] in task.returned), seed


def test_the_exam_has_every_resolution_and_every_trap():
    resolutions, traps = Counter(), Counter()
    for seed in EXAM_SEEDS:
        task = make_task(seed)
        resolutions[task.outcome.resolution] += 1
        traps.update(task.traps)
    assert set(resolutions) == set(RESOLUTIONS)
    assert all(count >= 5 for count in resolutions.values()), resolutions
    assert set(traps) == {"coupon", "half", "final_sale", "outside_window", "partial_bundle",
                          "whole_bundle", "shipping", "flagged", "over_limit"}


def test_the_expected_database_changes_only_the_ticket_order():
    for seed in EXAM_SEEDS:
        task = make_task(seed)
        changed = {oid for oid in task.orders if task.orders[oid] != task.expected_db[oid]}
        assert changed <= {task.order_id}
