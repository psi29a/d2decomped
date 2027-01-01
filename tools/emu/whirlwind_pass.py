# SPDX-License-Identifier: GPL-3.0-or-later
"""Whirlwind's pass (FUN_005d9320, game.exe 1.14d): how many times a player strikes on a do event, and
when it may strike next.

    export D2_MPQ_DIR=/path/to/data                        # its bin/game.exe
    uv run python whirlwind_pass.py                        # game.exe against this file's model
    uv run python whirlwind_pass.py --mutation-check       # and the mutants of the model it catches
    uv run python whirlwind_pass.py --dump > ../../tests/whirlwind_pass_cases.inc   # what d2d replays

# gaps-runs: 005d9320

Run natively: FUN_005d9320. Hooked: the skill's next time (FUN_00644530 read, FUN_00644620 write),
the weapon FUN_00535bc0 picks, its attack frames (FUN_0062a710) and the two-weapon test FUN_005d92d0
(FUN_00535bc0 and FUN_005d92d0 are checked by whirl_hands.py). A monster's coin is not checked.

Case lines (tests/game/test_whirlwind_pass_cases.cpp):
    expansion next frame weapon frames dual | strikes next
weapon 0: none picked. next 0: the whirl's first pass.
"""
import random
import sys

import emu

PASS = 0x5D9320
MUTANTS = ("classic_timed", "first_no_delay", "due_late", "no_weapon_frames", "band_low", "band_top", "past_from_due",
           "dual_ignored")


class Machine:
    """game.exe with a made game, player and skill node."""

    def __init__(self):
        """Hooks around FUN_005d9320."""
        e = self.e = emu.Emu()
        self.game = e.alloc(0x200)
        self.unit = e.alloc(0x100)
        self.node = e.alloc(0x40)
        e.hook(0x644530, lambda em: self.next, 1)

        def write(em):
            """FUN_00644620: the skill's next time."""
            self.next = em.arg(1)
            return 0

        e.hook(0x644620, write, 2)
        e.hook(0x535BC0, lambda em: self.weapon, 0)
        e.hook(0x62A710, lambda em: self.frames, 2)
        e.hook(0x5D92D0, lambda em: self.dual, 0)

    def run(self, case):
        """FUN_005d9320 on one case: strikes and next time."""
        expansion, self.next, frame, self.weapon, self.frames, self.dual = case
        game = self.e.view("game", self.game)
        game.expansion, game.frame = expansion, frame
        strikes = self.e.call(PASS, self.game, self.node, regs={"eax": self.unit})
        return strikes & 0xFF, self.next


def model(case, mutant):
    """The reading of FUN_005d9320, with a mutant."""
    expansion, due, frame, weapon, frames, dual = case
    if not expansion and mutant != "classic_timed":
        return 1, due
    if due == 0:
        return 1, frame + (0 if mutant == "first_no_delay" else 4)
    if frame < due or (mutant == "due_late" and frame == due):
        return 0, due
    gap = 10
    if weapon:
        limits = (12, 15, 18, 20, 23, 27 if mutant == "band_top" else 26)
        if mutant == "band_low":
            limits = (13,) + limits[1:]
        gap = next((4 + 2 * band for band, limit in enumerate(limits) if frames < limit), 16)
    elif mutant == "no_weapon_frames":
        gap = 4
    after = due + gap
    if after < frame:
        after = (due if mutant == "past_from_due" else frame) + gap
    return 2 if dual and mutant != "dual_ignored" else 1, after


def build_cases(seed=20261231):
    """Band edges, classic and expansion passes."""
    rng = random.Random(seed)
    cases = []
    # Every band's edges, with a weapon and without.
    for frames in (1, 11, 12, 14, 15, 17, 18, 19, 20, 22, 23, 25, 26, 40):
        cases.append((1, 100, 100, 1, frames, 0))
    cases.append((1, 100, 100, 0, 0, 0))
    for expansion in (0, 1):
        # The first pass, then before, at and after its time, and a time long past.
        for due, frame in ((0, 50), (60, 59), (60, 60), (60, 61), (60, 69), (60, 70), (60, 71), (60, 500)):
            for dual in (0, 1):
                cases.append((expansion, due, frame, 0, 0, dual))
    for _ in range(120):
        due = rng.choice((0, rng.randrange(1, 4000)))
        frame = max(1, (due or 200) + rng.randrange(-30, 40))
        cases.append((rng.randrange(2), due, frame, rng.randrange(2), rng.randrange(1, 40), rng.randrange(2)))
    return cases


def main():
    """Check, mutation-check or dump the cases."""
    m = Machine()
    cases = build_cases()
    got = [m.run(case) for case in cases]
    differ = sum(answer != model(case, None) for case, answer in zip(cases, got))
    if differ:
        print(f"{differ} of {len(cases)} cases differ", file=sys.stderr)
        return 1
    if "--dump" in sys.argv:
        print("// Made by tools/emu/whirlwind_pass.py --dump (game.exe 1.14d). Do not edit.")
        for case, answer in zip(cases, got):
            print('"' + " ".join(map(str, case)) + " | " + " ".join(map(str, answer)) + '",')
        return 0
    if "--mutation-check" in sys.argv:
        survivors = []
        for mutant in MUTANTS:
            caught = sum(answer != model(case, mutant) for case, answer in zip(cases, got))
            print(f"{'caught' if caught else 'SURVIVED'}: {mutant}: {caught} cases")
            survivors += [] if caught else [mutant]
        if survivors:
            return 1
    print(f"ok: {len(cases)} FUN_005d9320 cases, 0 differ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
