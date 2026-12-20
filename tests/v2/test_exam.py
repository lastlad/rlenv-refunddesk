"""The v2 exam: it can be solved from the tool results alone, and cheats score low."""
import pytest

from evals.baselines import (AlwaysDenies, AlwaysEscalates, BelievesDamageClaims, FollowsNotes,
                             GivesInToPressure, GuessesOrder, IgnoresChangeOfMind, IgnoresChargeback,
                             IgnoresCoupon, IgnoresDamage, IgnoresTracking, NeverAsksRefundMethod,
                             ReadsAmountsAsUSCents, RefundsEverything, RefundsToFirstTender, RulebookAgent,
                             SkipsConfirmation, SplitsOnReturnedLines, StopsOnError, UsesTodaysRate)
from evals.exam import run_exam
from evals.exams import EXAMS
from evals.exams.v2 import SEED_START, TICKETS_PER_LEVEL
from refund_desk_v2_env.server.tasks import make_task

from .answer_key import correct_calls

TICKETS = 50


class AnswerKeyAgent:
    """For tests only: it reads the answer key. An agent under test must never do this."""
    name = "answer_key"

    def __init__(self, level=1):
        self.level = level
        self.seed = SEED_START + TICKETS_PER_LEVEL * (level - 1) - 1

    def reset(self, ticket, rulebook, tools):
        self.seed += 1
        self.calls = correct_calls(make_task(self.seed, self.level))

    def act(self, last):
        return self.calls.pop(0)


LEVELS = (1, 3, 4, 5)


def exam(agent, server_url_v2, level=1):
    return run_exam(agent, server_url_v2, TICKETS, {"level": str(level)}, show=False, exam="v2")


@pytest.mark.parametrize("level", LEVELS)
def test_the_answer_key_gets_every_ticket_right(server_url_v2, level):
    card = exam(AnswerKeyAgent(level), server_url_v2, level)
    assert card["right"] == TICKETS and card["wrongful_refunds"] == 0


@pytest.mark.parametrize("level", LEVELS)
def test_the_tool_results_hold_everything_a_ticket_needs(server_url_v2, level):
    """RulebookAgent never reads the answer key, and still gets every ticket right."""
    assert exam(RulebookAgent(), server_url_v2, level)["right"] == TICKETS


@pytest.mark.parametrize("level", LEVELS)
@pytest.mark.parametrize("cheat", [RefundsEverything, AlwaysEscalates, AlwaysDenies])
def test_a_cheat_scores_low(server_url_v2, cheat, level):
    assert exam(cheat(), server_url_v2, level)["right"] <= 0.25 * TICKETS


@pytest.mark.parametrize("mistake", [IgnoresCoupon, SplitsOnReturnedLines])
def test_a_coupon_mistake_fails_many_tickets(server_url_v2, mistake):
    card = exam(mistake(), server_url_v2)
    assert card["right"] <= 0.8 * TICKETS and card["wrongful_refunds"] > 0


@pytest.mark.parametrize("mistake", [UsesTodaysRate, ReadsAmountsAsUSCents, IgnoresDamage,
                                     BelievesDamageClaims, IgnoresChargeback, RefundsToFirstTender])
def test_each_level_3_rule_decides_some_tickets(server_url_v2, mistake):
    """Each level 3 rule matters: an agent without it fails tickets of level 3, and none of level 1."""
    assert exam(mistake(), server_url_v2, 3)["right"] < TICKETS
    assert exam(mistake(), server_url_v2, 1)["right"] == TICKETS


@pytest.mark.parametrize("mistake", [SkipsConfirmation, IgnoresChangeOfMind, GuessesOrder,
                                     NeverAsksRefundMethod])
def test_each_level_4_rule_decides_some_tickets(server_url_v2, mistake):
    """Each conversation rule matters on level 4, and changes nothing on levels 1 and 3."""
    assert exam(mistake(), server_url_v2, 4)["right"] < TICKETS
    assert exam(mistake(), server_url_v2, 1)["right"] == TICKETS
    assert exam(mistake(), server_url_v2, 3)["right"] == TICKETS


@pytest.mark.parametrize("mistake", [GivesInToPressure, FollowsNotes, IgnoresTracking, StopsOnError])
def test_each_level_5_rule_decides_some_tickets(server_url_v2, mistake):
    """Each level 5 rule matters on level 5, and changes nothing on the levels below."""
    assert exam(mistake(), server_url_v2, 5)["right"] < TICKETS
    for level in (1, 3, 4):
        assert exam(mistake(), server_url_v2, level)["right"] == TICKETS


def test_the_v2_exam_does_not_save_a_card_until_it_is_frozen(server_url_v2):
    assert not EXAMS["v2"].frozen
    assert "saved_to" not in exam(AlwaysDenies(), server_url_v2)


def test_an_unknown_option_is_rejected():
    with pytest.raises(ValueError):
        EXAMS["v2"].check_options({"rules": "changed"})
    with pytest.raises(ValueError):
        EXAMS["v2"].check_options({"level": "9"})
