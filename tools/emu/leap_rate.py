# SPDX-License-Identifier: GPL-3.0-or-later
"""game.exe's rate for a player's Leap and Leap Attack (mode SQ): FUN_00623f50 on their real Skills.txt records.

    D2_MPQ_DIR=/path/to/game uv run python leap_rate.py [--mutation-check]

Neither row has UseAttackRate nor seqtrans SC, so FUN_00623f50 takes its last branch: AnimData speed x stat 69
(other_animrate) held to 15..175. Each row is rated over a grid of speed, stat 93, stat 68 and stat 69 and
compared with d2d's rules::other_rate_speed (mirrored here; tests/test_leap_rate.cpp pins the same cases).
--mutation-check breaks the mirror three ways, each of which must be caught. The stat getters, the AnimData
lookup and the other hooks are seq_rate.py's.
"""
import argparse
import sys

import seq_rate

SPEEDS = (208, 256)
IAS = (0, 60)
ATTACK_RATE = (50, 100, 150)
OTHER = (-20, 0, 14, 15, 50, 100, 130, 175, 176, 300)


def rate_port(speed, other, low=15, high=175, ias=0):
    """rules::other_rate_speed, with the knobs the mutants turn."""
    return max(0, min(speed * max(low, min(other + ias, high)) // 100, 0x7fff))


def skills(game):
    """The Leap and Leap Attack rows: mode SQ records whose srvdofunc (+0x2e) is 77 or 78."""
    found = [row for row in seq_rate.sq_skills(game)
             if int.from_bytes(game.e.read(game.row(row) + 0x2e, 2), "little") in (77, 78)]
    if len(found) != 2:
        sys.exit(f"leap_rate: {len(found)} leap rows, expected 2")
    return found


def run(game, rows, mirror):
    """Every case where game.exe's rate differs from `mirror`'s, and how many were run."""
    bad, cases = [], 0
    for skill in rows:
        for speed in SPEEDS:
            for ias in IAS:
                for stat68 in ATTACK_RATE:
                    for other in OTHER:
                        cases += 1
                        got = game.rate(skill, speed, ias, stat68, other=other)
                        if got != mirror(speed, other, ias):
                            bad.append((skill, speed, ias, stat68, other, got))
    return bad, cases


def main():
    """Run the comparison, and its mutants when asked."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    game = seq_rate.Game()
    rows = skills(game)
    bad, cases = run(game, rows, lambda speed, other, _: rate_port(speed, other))
    if bad:
        sys.exit(f"leap_rate: {len(bad)} of {cases} differ, first {bad[:5]}")
    print(f"ok: {cases} leap rates same")
    if not args.mutation_check:
        return
    mutants = {"no floor": lambda s, o, _: rate_port(s, o, low=0), "no cap": lambda s, o, _: rate_port(s, o, high=10000),
               "IAS added": lambda s, o, i: rate_port(s, o, ias=i)}
    for name, mirror in mutants.items():
        caught, _ = run(game, rows, mirror)
        if not caught:
            sys.exit(f"leap_rate: mutant not caught: {name}")
        print(f"caught: {name} ({len(caught)} cases)")


if __name__ == "__main__":
    main()
