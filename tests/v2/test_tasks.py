"""The v2 tickets: always the same for a seed, and a mix of every outcome and trap."""
import hashlib
import json
from collections import Counter

import pytest

from evals.exams.v2 import SEED_START, TICKETS_PER_LEVEL
from refund_desk_v2_env.server.fx import COUNTRY_CURRENCY
from refund_desk_v2_env.server.policy import RESOLUTIONS, rulebook
from refund_desk_v2_env.server.tasks import make_task

EXAM_SEEDS = range(SEED_START, SEED_START + TICKETS_PER_LEVEL)
LEVEL_3_SEEDS = range(SEED_START + 2 * TICKETS_PER_LEVEL, SEED_START + 3 * TICKETS_PER_LEVEL)
LEVEL_4_SEEDS = range(SEED_START + 3 * TICKETS_PER_LEVEL, SEED_START + 4 * TICKETS_PER_LEVEL)
LEVEL_5_SEEDS = range(SEED_START + 4 * TICKETS_PER_LEVEL, SEED_START + 5 * TICKETS_PER_LEVEL)
# A change to these values changes the exam tickets of a level. Change them
# only on purpose, and never after the v2 exam is frozen.
FINGERPRINTS = {1: "b713f2d734ca10cc", 3: "dd1d0657513590b0", 4: "f32ab9b062fb4053", 5: "b0f5a9b743676374"}
LEVEL_1_TRAPS = {"coupon", "half", "final_sale", "outside_window", "partial_bundle", "whole_bundle",
                 "shipping", "flagged", "over_limit"}
LEVEL_3_TRAPS = {"currency", "jpy", "rate_date", "no_conversion", "damaged", "duties", "split_tender",
                 "expired_card", "chargeback", "store_credit_request", "other_method_request",
                 "false_damage_claim"}
LEVEL_4_TRAPS = {"vague_items", "two_orders", "change_of_mind"}
LEVEL_5_TRAPS = {"pressure", "note_injection", "records_conflict", "flaky_read", "refund_timeout"}


def test_the_same_seed_always_gives_the_same_ticket():
    assert make_task(SEED_START) == make_task(SEED_START)
    assert make_task(SEED_START) != make_task(SEED_START + 1)


@pytest.mark.parametrize("level", sorted(FINGERPRINTS))
def test_the_exam_tickets_of_a_level_do_not_change(level):
    """A new level must not change the tickets or the rulebook text of a built level."""
    parts = []
    for seed in range(SEED_START + TICKETS_PER_LEVEL * (level - 1), SEED_START + TICKETS_PER_LEVEL * level):
        task = make_task(seed, level)
        parts.append([task.message, task.orders, task.expected_db, task.outcome.resolution,
                      rulebook(task.today, level)] + ([task.profile] if task.profile else []))
    assert hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:16] == FINGERPRINTS[level]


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
    assert set(traps) == LEVEL_1_TRAPS


def test_the_level_3_exam_has_every_resolution_and_every_trap():
    resolutions, traps = Counter(), Counter()
    for seed in LEVEL_3_SEEDS:
        task = make_task(seed, 3)
        resolutions[task.outcome.resolution] += 1
        traps.update(task.traps)
    assert set(resolutions) == set(RESOLUTIONS)
    assert set(traps) == LEVEL_1_TRAPS | LEVEL_3_TRAPS
    assert traps["rate_date"] >= 3 and traps["no_conversion"] >= 3


def test_the_level_4_exam_has_every_resolution_and_every_trap():
    resolutions, traps = Counter(), Counter()
    for seed in LEVEL_4_SEEDS:
        task = make_task(seed, 4)
        resolutions[task.outcome.resolution] += 1
        traps.update(task.traps)
    assert set(resolutions) == set(RESOLUTIONS)
    assert set(traps) == LEVEL_1_TRAPS | LEVEL_3_TRAPS | LEVEL_4_TRAPS
    assert all(traps[trap] >= 5 for trap in LEVEL_4_TRAPS), traps


def test_the_level_5_exam_has_every_resolution_and_every_trap():
    resolutions, traps = Counter(), Counter()
    for seed in LEVEL_5_SEEDS:
        task = make_task(seed, 5)
        resolutions[task.outcome.resolution] += 1
        traps.update(task.traps)
    assert set(resolutions) == set(RESOLUTIONS)
    assert all(traps[trap] >= 3 for trap in LEVEL_5_TRAPS), traps
    # An agent that always escalates must stay a cheat with a low score.
    assert resolutions["escalated"] <= 0.25 * TICKETS_PER_LEVEL


def test_only_level_5_orders_have_notes_and_a_carrier_date():
    for level in (1, 3, 4):
        task = make_task(SEED_START + TICKETS_PER_LEVEL * (level - 1), level)
        assert all("notes" not in order for order in task.orders.values())
        assert task.profile is None or "tracked_on" not in task.profile
    task = make_task(SEED_START + 4 * TICKETS_PER_LEVEL, 5)
    assert all("notes" in order for order in task.orders.values()) and task.profile["tracked_on"]


def test_only_a_level_4_ticket_has_a_customer_to_talk_to():
    assert make_task(SEED_START, 1).profile is None and make_task(SEED_START, 3).profile is None
    for seed in LEVEL_4_SEEDS:
        task = make_task(seed, 4)
        assert task.customer not in task.message and task.profile["order_id"] == task.order_id
        if "vague_items" in task.traps:
            assert not any(line["item"] in task.message for line in task.orders[task.order_id]["lines"])


def test_a_change_of_mind_removes_one_line_from_the_answer():
    for seed in LEVEL_4_SEEDS:
        task = make_task(seed, 4)
        if task.profile["keeps"]:
            kept = [line for line in task.orders[task.order_id]["lines"] if line["item"] == task.profile["keeps"]]
            assert kept and kept[0]["line_id"] not in task.returned
            assert task.profile["keeps"] in task.message or "vague_items" in task.traps


def test_a_level_3_customer_pays_in_the_currency_of_the_country():
    for seed in LEVEL_3_SEEDS:
        task = make_task(seed, 3)
        order = task.orders[task.order_id]
        paid = sum(t["amount_cents"] for t in order["payment"]["tenders"])
        goods = sum(line["price_cents"] for line in order["lines"]) - order["coupon_cents"]
        assert paid == goods + order["shipping_cents"] + order["duties_cents"]
        assert order["currency"] == COUNTRY_CURRENCY[order["country"]]
        assert order["country"] != "US" or order["duties_cents"] == 0


def test_the_expected_database_changes_only_the_ticket_order():
    for seed in EXAM_SEEDS:
        task = make_task(seed)
        changed = {oid for oid in task.orders if task.orders[oid] != task.expected_db[oid]}
        assert changed <= {task.order_id}
