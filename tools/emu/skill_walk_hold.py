# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether the walk up to a skill's target holds that skill in game.exe.

    export D2_MPQ_DIR=/path/to/d2
    uv run python skill_walk_hold.py
    uv run python skill_walk_hold.py --mutation-check

FUN_00549ba0 (C->S 0x06 / 0x0d), FUN_00548a50, FUN_00580a70, the walk start at
FUN_0057f190, FUN_0057f090, FUN_00620210 and the weapon switch's gate
FUN_0054ce70 -> FUN_00620250 run, on a made-up player whose skill list's used
skill (+0x10) starts set. Hooked, so not claimed: the skill node's lookups and
gates, the reach tests, the mode gates FUN_0057edd0 / FUN_0057eec0 (both
allow), the pending interact's store FUN_00460780, the path calls, the mode
setters, the attack's own mode start and the switch itself (FUN_005616a0).
No MPQ data is read.
"""
# gaps-runs: 0x549ba0 0x548a50 0x580a70 0x57f190 0x57f090 0x620210 0x620250 0x54ce70
import sys

import emu

WALK_MODE, ATTACK_MODE = 3, 7                  # run, A1
NODE, STALE = 0x1111, 0x2222                   # the clicked skill's node; what the list held before
MUTANTS = ("walk_holds_skill", "walk_keeps_old", "in_reach_holds_nothing", "switch_refused_on_walk")
# game.exe callee: its stack args (popped by the callee).
ZERO = {0x6235A0: 1, 0x647960: 2, 0x639DF0: 2, 0x460780: 2, 0x648B90: 2, 0x648DC0: 1, 0x625480: 3,
        0x620BB0: 1, 0x61AB00: 1, 0x649970: 3, 0x553570: 1, 0x553990: 0, 0x553F00: 0, 0x5541B0: 0}


def need(cond, what):
    """Stop the run on something the reading doesn't expect (python -O keeps it)."""
    if not cond:
        raise SystemExit(f"skill_walk_hold: {what}")


def run(range_kind, in_reach, exe=None):
    """A skill clicked on a unit, then a weapon switch: (walked, used skill, switches).

    range_kind is FUN_00645460's answer (1 melee, 4 walks first, 2 ranged)."""
    e = emu.Emu(exe=exe)
    for address, (name, _) in list(e.slots.items()):
        if name == "IsBadCodePtr":
            e.slots[address] = (name, lambda _: (0, 1))
    game, unit, pdata, skills, path, target, row, node = (e.alloc(0x400) for _ in range(8))
    e.w32(unit + 0x14, pdata)
    e.w32(unit + 0x2C, path)
    e.w32(unit + 0xA8, skills)
    e.w32(unit + 0x10, 1)                                    # neutral
    e.w32(skills + 0x10, STALE)
    e.w32(game + 0x70, 1)                                    # an expansion game
    e.mu.mem_write(row + 7, b"\0")
    switches, walks = [], []
    for address, nstack in ZERO.items():
        e.hook(address, lambda _: 0, nstack)
    e.hook(0x644140, lambda _: row, 0)                       # the skill's row
    e.hook(0x643860, lambda _: ATTACK_MODE, 2)               # its mode
    e.hook(0x552F60, lambda _: target, 1)
    e.hook(0x645460, lambda _: range_kind, 2)
    e.hook(0x622DC0, lambda _: 0, 1)
    e.hook(0x622C40, lambda _: int(in_reach), 3)
    e.hook(0x643CE0, lambda _: 1, 3)                         # the node's skill id
    e.hook(0x57EDD0, lambda _: 1, 0)
    e.hook(0x57EEC0, lambda _: 1, 3)
    e.hook(0x648780, lambda _: 1, 1)                         # the path has a step
    e.hook(0x57FEF0, lambda _: 0, 2)                         # the attack mode's start at a unit
    e.hook(0x5616A0, lambda _: switches.append(1) or e.w32(e.arg(0), 1) or 0, 1)
    e.hook(0x460780, lambda _: walks.append(1) or 0, 2)
    e.call(0x549BA0, game, 1, 2, 1, ecx=unit, regs={"eax": NODE}, require_return=True, limit=20000)
    held = e.r32(skills + 0x10)
    e.call(0x54CE70, 0, 1, ecx=game, edx=unit, require_return=True, limit=20000)
    return bool(walks), held, bool(switches)


def expected(range_kind, in_reach, mutant=None):
    """What the reading says run() answers, or a wrong reading of it."""
    walked = range_kind == 4 or (range_kind == 1 and not in_reach)
    if walked:
        held = 0                                             # FUN_0057f090: FUN_00620210(unit, 0)
        held = NODE if mutant == "walk_holds_skill" else STALE if mutant == "walk_keeps_old" else held
    else:
        held = 0 if mutant == "in_reach_holds_nothing" else NODE
    switches = held == 0 and not (walked and mutant == "switch_refused_on_walk")
    return walked, held, switches


def main():
    """Every range kind in and out of reach; with --mutation-check, every wrong reading is caught."""
    cases = [(kind, reach) for kind in (1, 2, 4) for reach in (False, True)]
    answers = {case: run(*case) for case in cases}
    for case, answer in answers.items():
        need(answer == expected(*case), f"{case}: game.exe {answer}, read {expected(*case)}")
    print(f"skill_walk_hold: {len(cases)} cases match game.exe")
    if "--mutation-check" in sys.argv:
        for mutant in MUTANTS:
            caught = sum(answers[case] != expected(*case, mutant=mutant) for case in cases)
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"  mutant {mutant}: caught in {caught} cases")


if __name__ == "__main__":
    main()
