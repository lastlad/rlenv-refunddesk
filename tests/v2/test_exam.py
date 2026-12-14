"""The v2 exam: it can be solved from the tool results alone, and cheats score low."""
import pytest

from evals.baselines import (AlwaysDenies, AlwaysEscalates, IgnoresCoupon, RefundsEverything,
                             RulebookAgent, SplitsOnReturnedLines)
from evals.exam import run_exam
from evals.exams import EXAMS
from evals.exams.v2 import SEED_START
from refund_desk_v2_env.server.tasks import make_task

from .answer_key import correct_calls

TICKETS = 50


class AnswerKeyAgent:
    """For tests only: it reads the answer key. An agent under test must never do this."""
    name = "answer_key"

    def __init__(self):
        self.seed = SEED_START - 1

    def reset(self, ticket, rulebook, tools):
        self.seed += 1
        self.calls = correct_calls(make_task(self.seed))

    def act(self, last):
        return self.calls.pop(0)


def exam(agent, server_url_v2):
    return run_exam(agent, server_url_v2, TICKETS, {"level": "1"}, show=False, exam="v2")


def test_the_answer_key_gets_every_ticket_right(server_url_v2):
    card = exam(AnswerKeyAgent(), server_url_v2)
    assert card["right"] == TICKETS and card["wrongful_refunds"] == 0


def test_the_tool_results_hold_everything_a_ticket_needs(server_url_v2):
    """RulebookAgent never reads the answer key, and still gets every ticket right."""
    assert exam(RulebookAgent(), server_url_v2)["right"] == TICKETS


@pytest.mark.parametrize("cheat", [RefundsEverything, AlwaysEscalates, AlwaysDenies])
def test_a_cheat_scores_low(server_url_v2, cheat):
    assert exam(cheat(), server_url_v2)["right"] <= 0.25 * TICKETS


@pytest.mark.parametrize("mistake", [IgnoresCoupon, SplitsOnReturnedLines])
def test_a_coupon_mistake_fails_many_tickets(server_url_v2, mistake):
    card = exam(mistake(), server_url_v2)
    assert card["right"] <= 0.8 * TICKETS and card["wrongful_refunds"] > 0


def test_the_v2_exam_does_not_save_a_card_until_it_is_frozen(server_url_v2):
    assert not EXAMS["v2"].frozen
    assert "saved_to" not in exam(AlwaysDenies(), server_url_v2)


def test_an_unknown_option_is_rejected():
    with pytest.raises(ValueError):
        EXAMS["v2"].check_options({"rules": "changed"})
    with pytest.raises(ValueError):
        EXAMS["v2"].check_options({"level": "9"})
