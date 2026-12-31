# SPDX-License-Identifier: GPL-3.0-or-later
"""Radament's hand of god as it ends (client hit 37): its count of holy bolts, against the model client_shows.py has of it.

    uv run python radament_hand.py [cases] [seed]
    uv run python radament_hand.py --mutation-check

FUN_004d1bd0 runs whole, which is FUN_004d1be4 past its return for a struck unit (forced here on one case in four).
Compared: each bolt's row, spot and aim, and the client seed after. d2d's own is tests/game/test_client_shows.cpp.
"""
# gaps-runs: 004d1be4
import sys

import client_shows
from _mutants import mutant, report
from client_shows import Seed

KIND = "radament_hand"
MUTANTS = (("range(show.d28)", "range(show.d28 + 1)"), ("Seed(show.d2c)", "Seed(show.d2c + 1)"), ("while x == 0 and y == 0", "while x == 0 or y == 0"),
           ("if show.struck", "if False"), ("make(349", "make(350"), ("% 20 - 10, show", "% 21 - 10, show"))


def hand(show):
    """The model of client_shows.py, with the unit it strikes: nothing then, its seed as it was."""
    if show.struck:
        return
    show.seed = Seed(show.d2c)
    for _ in range(show.d28):
        x = y = 0
        while x == 0 and y == 0:
            x, y = show.seed.next() % 20 - 10, show.seed.next() % 20 - 10
        show.make(349, to=(x, y), bolt=1)


def main():
    numbers = [int(word) for word in sys.argv[1:] if word.isdigit()]
    count, seed = (numbers + [400, 7][len(numbers):])[:2]
    spec = client_shows.KINDS[KIND]
    planted = {f"{old} -> {new}": mutant(hand, old, new) for old, new in MUTANTS} if "--mutation-check" in sys.argv else {}
    caught = dict.fromkeys(planted, False)
    spec["call"] = lambda game, case: ((), {"regs": {"ecx": game.first["at"], "edx": game.owner["at"] if case["id"] % 4 == 3 else 0}})
    game, bad, ran, bolts, struck = client_shows.Game(), 0, 0, 0, 0
    game.prepare(spec["address"], spec["real"])
    for case in client_shows.gen(count, seed, [KIND]):
        if case["id"] % 4 == 0:
            case["d28"] = case["id"] // 4 % 3 - 1                  # none, or fewer
        events, after = game.run(spec, case)

        def modelled(model, case=case):
            show = client_shows.Show(case, game.tables["missiles"])
            show.tables, show.mis = game.tables, game.missiles
            show.struck = case["id"] % 4 == 3
            model(show)
            return client_shows.fold(show.events), show.seed.low, show.seed.high

        real = client_shows.fold(events), after[0], after[1]
        ran, bolts, struck = ran + 1, bolts + bool(events), struck + (case["id"] % 4 == 3)
        if modelled(hand) != real:
            bad += 1
            if bad < 4:
                print(f"DIFFERS {case}\n  game.exe {real}\n  model    {modelled(hand)}")
        for label, model in planted.items():
            caught[label] = caught[label] or modelled(model) != real
    print(f"{ran} cases ({bolts} with bolts, {struck} on a struck unit), {bad} differ")
    sys.exit(1 if bad else report(caught) if planted else 0)


if __name__ == "__main__":
    main()
