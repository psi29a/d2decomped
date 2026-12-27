# SPDX-License-Identifier: GPL-3.0-or-later
"""The colour of the two skill buttons: game.exe 1.14d's FUN_00496cf0 with
FUN_00496be0, FUN_004a8d30, FUN_004d9fc0, FUN_00647960 and the icon's draw
FUN_004a9690 run for real, against a model.

Run: cd tools/emu && uv run python skill_button_state.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00496cf0 FUN_00496be0 FUN_004a8d30 FUN_004d9fc0

Given for each hand: the skill's level and flags (InTown, aura) and the answers of
the checks FUN_00647960 makes (weapon, mana, state); and whether the player is in
town and still in the client's cast delay (0x7a04fc against the frame). Logged: the
skill and the draw colour the icon's blit gets (FUN_004f64b0's last word).

`--dump` prints tests/skill_button_colour_cases.inc for tests/game/test_skill_button.cpp:
FUN_004d9fc0's status, in a town, the skill's InTown, the colour.
"""
import argparse
import hashlib
import itertools
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
AURA, IN_TOWN, IN_GAME = 0x20, 0x100, 0x400            # Skills.txt +4
ATTACK, FIRST = 0, 6                                   # ids: Attack, then the hands' own
PLAIN, RED, GOLD = 0, 1, 4
MUTATIONS = ("weapon_only", "town_ignored", "delay_ignored", "aura_plain", "aura_checked", "level_kept", "town_after_aura")


def model(case, bug=None):
    """(skill, colour) for the left button, then the right."""
    (town, delay, hands) = case
    drawn = []
    for skill, (level, flags, weapon, mana, state) in enumerate(hands, FIRST):
        if level < 1 and bug != "level_kept":          # gone to Attack
            skill, flags, weapon, mana, state = ATTACK, IN_TOWN, True, True, True
        delayed = delay and bug != "delay_ignored"
        if flags & AURA and bug != "aura_checked":
            colour = PLAIN if bug == "aura_plain" else GOLD
        elif bug == "weapon_only":
            colour = PLAIN if weapon else RED
        else:
            colour = PLAIN if weapon and mana and state and not delayed else RED
        if town and not flags & IN_TOWN and bug != "town_ignored" and not (colour == GOLD and bug == "town_after_aura"):
            colour = RED
        drawn.append((skill, colour))
    return drawn


class Rig:
    def __init__(self, exe):
        self.machine = machine = emu.Emu(str(exe))
        self.player, tables, self.rows, looks = machine.alloc(0x100), machine.alloc(0x1000), machine.alloc(0x23C * 10), machine.alloc(0x120)
        self.entries = [machine.alloc(0x40) for _ in range(3)]       # Attack, left, right
        machine.w32(0x744304, tables)
        for offset, value in ((0xB98, self.rows), (0xBA0, 10), (0xB8C, looks), (0xB94, 1)):
            machine.w32(tables + offset, value)
        for skill in range(10):
            machine.w32(self.rows + 0x23C * skill, skill)
        for entry, skill in zip(self.entries, (ATTACK, FIRST, FIRST + 1)):
            machine.w32(entry, self.rows + 0x23C * skill)
            machine.w32(entry + 0x34, 0xFFFFFFFF)                    # the character's own
        read = machine.mu.reg_read

        def stack(index):
            return machine.r32(read(UC_X86_REG_ESP) + 4 + 4 * index)

        def reset(hand):
            def run(_):
                self.held[hand] = 0
                return 1
            return run

        def of(slot):
            """The answer `slot` of the hand whose button is being drawn."""
            return lambda _: int(self.now[slot])

        def blit(_):
            self.colours.append(stack(5))
            return 1

        for address, answer, count in (
                (0x463DD0, lambda _: self.player, 0), (0x463DE0, lambda _: self.player, 0),
                (0x620190, lambda _: self.entries[self.held[0]], 1), (0x6201D0, lambda _: self.entries[self.held[1]], 1),
                (0x643CE0, lambda _: 0, 3), (0x6470F0, lambda _: 1, 4), (0x643BC0, reset(0), 3), (0x643C50, reset(1), 3),
                (0x6442A0, self.level, 3), (0x4A8C80, lambda _: 1, 0), (0x620BB0, lambda _: 1, 1),
                (0x61AB00, lambda _: int(self.case[0]), 1), (0x6450F0, lambda _: 0, 1),
                (0x647640, of(2), 0), (0x643F80, of(2), 1), (0x647540, of(3), 0), (0x644060, of(4), 0),
                (0x6440F0, of(3), 0), (0x647840, lambda _: 1, 0), (0x6478F0, lambda _: 1, 1),
                (0x44DA90, lambda _: 100, 0), (0x468730, lambda _: 0, 0), (0x468740, lambda _: 0, 0),
                (0x4F64B0, blit, 6), (0x4A8ED0, lambda _: 0, 1), (0x4A9300, lambda _: 0, 1), (0x4A9260, lambda _: 0, 2),
                (0x4A8D50, lambda _: 0, 4)):
            machine.hook(address, answer, count)

    def level(self, machine):
        """FUN_006442a0: also notes whose checks come next."""
        entry = machine.r32(machine.mu.reg_read(UC_X86_REG_ESP) + 8)
        index = self.entries.index(entry)
        self.now = (1, IN_TOWN | IN_GAME, True, True, True) if index == 0 else self.case[2][index - 1]
        return self.now[0]

    def run(self, case):
        self.case, self.held, self.colours, machine = case, [1, 2], [], self.machine
        for skill, flags in ((ATTACK, IN_TOWN), *((FIRST + hand, case[2][hand][1]) for hand in (0, 1))):
            machine.w32(self.rows + 0x23C * skill + 4, flags | IN_GAME)
        for address, value in ((0x71146C, 800), (0x711470, 600), (0x7A04FC, 101 if case[1] else 100)):
            machine.w32(address, value)
        machine.call(0x496CF0, limit=20000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("FUN_00496cf0 did not return")
        return list(zip(((ATTACK, FIRST, FIRST + 1)[held] for held in self.held), self.colours))

    def status(self, case):
        """FUN_004d9fc0 of the left hand's skill."""
        self.run(case)
        self.now = case[2][0]
        return self.machine.call(0x4D9FC0, ecx=self.player, edx=self.entries[1], limit=20000)


def dump(rig):
    """Each (status, town, InTown) game.exe reaches, with its colour."""
    rows = {}
    for town, delay, aura, in_town, weapon, mana, state in itertools.product((False, True), repeat=7):
        hand = (1, aura * AURA | in_town * IN_TOWN, weapon, mana, state)
        case = (town, delay, (hand, hand))
        key = (rig.status(case), int(town), int(in_town))
        colour = rig.run(case)[0][1]
        if rows.setdefault(key, colour) != colour:
            raise SystemExit(f"FAIL {key} has two colours")
    for key in sorted(rows):
        print("{ " + ", ".join(map(str, (*key, rows[key]))) + " },")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=2000)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--dump", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig, rng = Rig(exe), random.Random(args.seed)
    if args.dump:
        dump(rig)
        return

    def hand():
        return (rng.choice((0, 1, 5, 20)), rng.choice((0, IN_TOWN)) | rng.choice((0, 0, AURA)), rng.random() < 0.8, rng.random() < 0.7, rng.random() < 0.9)

    cases = [(rng.random() < 0.4, rng.random() < 0.2, (hand(), hand())) for _ in range(args.count)]
    runs = [rig.run(case) for case in cases]

    def difference(bug=None):
        return next((f"town {case[0]}, delay {case[1]}, hands (level, flags, weapon, mana, state) {case[2]}: game.exe {got}, model {model(case, bug)}"
                     for case, got in zip(cases, runs) if got != model(case, bug)), None)

    if found := difference():
        raise SystemExit(f"FAIL {found}")
    colours = [colour for got in runs for _, colour in got]
    print(f"ok: {len(runs)} pairs of buttons, {colours.count(RED)} red, {colours.count(GOLD)} gold, {colours.count(PLAIN)} plain")
    if args.mutation_check:
        for bug in MUTATIONS:
            if not (caught := difference(bug)):
                raise SystemExit(f"FAIL mutation {bug} not caught")
            print(f"caught {bug}: {caught}")


if __name__ == "__main__":
    main()
