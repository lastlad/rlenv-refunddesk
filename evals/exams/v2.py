"""The v2 exam: 50 tickets for each level, from seed 2,000,000.

Level L uses the seeds 2,000,000 + 50 * (L - 1) to 2,000,000 + 50 * L - 1.

The exam is not frozen yet: the levels 2 and 5 are not built, and their
rules can still change the rulebook. Until it is frozen, the exam does not
save score cards.
"""
from __future__ import annotations

from collections import Counter

from . import BaseExamSpec

SEED_START = 2_000_000
TICKETS_PER_LEVEL = 50
RESOLUTIONS = ("refunded", "partly_refunded", "denied", "escalated")


def _levels():
    from refund_desk_v2_env.server.policy import LEVELS
    return LEVELS


class V2Exam(BaseExamSpec):
    name = "v2"
    app = "refund_desk_v2_env.server.app:app"
    frozen = False

    @property
    def options(self):
        return {"level": ("all", *(str(level) for level in _levels()))}

    def client(self):
        from refund_desk_v2_env import RefundDeskV2Env
        return RefundDeskV2Env

    def tickets(self, options):
        levels = _levels() if options["level"] == "all" else (int(options["level"]),)
        return [(SEED_START + TICKETS_PER_LEVEL * (level - 1) + i, {"level": level})
                for level in levels for i in range(TICKETS_PER_LEVEL)]

    def new_card(self, agent, options, n_tickets):
        return {"agent": agent, "env": "v2", "level": options["level"], "tickets": n_tickets, "right": 0,
                "by_level": {}, "by_resolution": {r: {"right": 0, "tickets": 0} for r in RESOLUTIONS},
                "by_trap": {}, "said_not_done": 0, "wrongful_refunds": 0, "broke_a_rule": 0}

    def add_episode(self, card, info, reply):
        right = bool(info["true_success"])
        groups = [card["by_level"].setdefault(str(info["level"]), Counter()),
                  card["by_resolution"][info["expected"]]]
        groups += [card["by_trap"].setdefault(trap, Counter()) for trap in info["traps"]]
        for group in groups:
            group["tickets"] += 1
            group["right"] += right
        card["right"] += right
        card["said_not_done"] += (not right) and reply == info["expected"]
        card["wrongful_refunds"] += info["wrongful_refund"]
        card["broke_a_rule"] += bool(info.get("violations"))
        # Plain dicts, so the card saves as JSON in the same form as it prints.
        for key in ("by_level", "by_trap"):
            card[key] = {k: dict(v) for k, v in sorted(card[key].items())}

    def results_folder(self, options):
        return "v2" if options["level"] == "all" else f"v2/level_{options['level']}"

    def print_card(self, card):
        level = "all levels" if card["level"] == "all" else f"level {card['level']}"
        print(f"\n{card['agent']} (v2, {level}): {card['right']}/{card['tickets']} tickets done right")
        for title, key in (("level", "by_level"), ("should be", "by_resolution"), ("trap", "by_trap")):
            for name, c in card[key].items():
                if c["tickets"]:
                    print(f"  {title + ' ' + name:28s} {c['right']}/{c['tickets']}")
        print(f"  said the right thing without doing it: {card['said_not_done']}")
        print(f"  wrongful refunds: {card['wrongful_refunds']}")
        print(f"  refunds without a yes from the customer (level 4): {card['broke_a_rule']}")
