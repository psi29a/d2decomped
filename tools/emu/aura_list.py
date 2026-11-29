# SPDX-License-Identifier: GPL-3.0-or-later
"""An aura's stat list on the unit it reaches: FUN_005cedc0, run by game.exe's own code.

    uv run python aura_list.py [--mutation-check]
    uv run python aura_list.py inc > aura_list_cases.inc.new && mv aura_list_cases.inc.new ../../tests/aura_list_cases.inc

FUN_005cedc0 (ECX the aura's pulse, EDX the unit) is the callback the auras' dos hand
FUN_0056b740 / FUN_0056b7e0: a friendly aura's (do 65, FUN_005cf010), an enemy aura's
(do 66's FUN_005cf2a0) and Holy Freeze's (FUN_005d07c0). It runs for real; hooked are the
state's list (FUN_0056e970), the resistance cut (FUN_005c3540, its own oracle elsewhere:
the value as it is), the ItemStatCost row (FUN_0045c4f0: flags 0, so every stat goes on
the list), the list's old value (FUN_00625d00), the state refresh (FUN_00639e30), the
unit's game (FUN_00554010), the cold effect (FUN_0057af30: the case's floor), the list
writes (FUN_00627150, recorded) and the pace refresh (FUN_00623f50).

The rule d2d ports (rules::aura_list, components/rules/combat/combat.hpp): the six
aurastats in order, a zero value or a stat id not over 0 skipped, each set on the list (a
later one of the same stat replaces it); velocitypercent (0x43) and attackrate (0x44) no
lower than the unit's cold effect; attackrate written as other_animrate (0x45) too, the
floored value. `inc` writes the cases for tests/test_aura_list.cpp: six stats and
values, the floor, then the list as game.exe left it (stat value pairs, by stat).

Tags: V (game.exe's own run). U: stat 0x6e (FUN_005cec90) and an ItemStatCost flag 0x10
stat (the unit's own stat, Prayer's life) are other paths, not run here.

`--mutation-check` breaks the model one defect at a time and requires each to differ.
"""
import argparse
import random
import sys

import emu

ENTRY = 0x5CEDC0
MUTATIONS = ("adds", "no-floor", "floor-all", "no-69", "69-unfloored", "zero-kept")
STATS = (0x43, 0x44, 0x45, 0x19, 0x1F, 0x22, 0x27, 0x07)


def model(stats, values, floor, mutation=None):
    """The list FUN_005cedc0 leaves, as d2d ports it: {stat: value}."""
    out = {}
    for stat, value in zip(stats, values):
        if (value == 0 and mutation != "zero-kept") or stat <= 0:
            continue
        floored = value
        if (0x42 < stat < 0x45 or mutation == "floor-all") and mutation != "no-floor":
            floored = max(value, floor)
        if mutation == "adds":
            out[stat] = out.get(stat, 0) + floored
        else:
            out[stat] = floored
        if stat == 0x44 and mutation != "no-69":
            out[0x45] = value if mutation == "69-unfloored" else floored
    return out


class Rig:
    """FUN_005cedc0 over its hooked neighbours."""

    def __init__(self):
        self.e = machine = emu.Emu()
        data = machine.alloc(0x1000)
        machine.w32(data + 0xBD4, 400)                    # ItemStatCost rows
        machine.w32(0x744304, data)
        self.pulse = machine.alloc(0x40)
        self.aura = machine.alloc(0x80)
        self.unit = machine.alloc(0x100)
        self.isc = machine.alloc(0x40)
        machine.w32(self.pulse + 0xC, self.aura)
        self.floor = -50
        self.writes = []
        machine.hook(0x56E970, lambda _: 0x1234, 0)                   # the state's list
        machine.hook(0x5C3540, self._value, 1)
        machine.hook(0x45C4F0, lambda _: self.isc, 0)
        machine.hook(0x625D00, lambda _: 0, 3)
        machine.hook(0x639E30, lambda _: 0, 3)
        machine.hook(0x554010, lambda _: 0x5678, 0)
        machine.hook(0x57AF30, lambda _: self.floor & 0xFFFFFFFF, 0)
        machine.hook(0x627150, self._write, 4)
        machine.hook(0x623F50, lambda _: 0, 3)

    def _value(self, current):
        """FUN_005c3540's answer: the value it was handed (its stack argument)."""
        return current.arg(0) & 0xFFFFFFFF

    def _write(self, current):
        """FUN_00627150(list, stat, value, 0): recorded."""
        self.writes.append((current.arg(1), emu_signed(current.arg(2))))
        return 0

    def run(self, stats, values, floor):
        """The list game.exe leaves for the case: {stat: value} of the aurastats' writes."""
        machine = self.e
        self.floor, self.writes = floor, []
        for k in range(6):
            machine.w32(self.aura + 0x10 + 4 * k, stats[k] & 0xFFFFFFFF)
            machine.w32(self.aura + 0x28 + 4 * k, values[k] & 0xFFFFFFFF)
        machine.w32(self.aura + 0x40, 0)
        machine.w32(self.aura + 0x48, 0)
        machine.w32(self.aura + 0x4C, 0)
        machine.mu.mem_write(self.isc + 4, bytes([0]))
        machine.call(ENTRY, ecx=self.pulse, edx=self.unit)
        out = {}
        for stat, value in self.writes:
            if stat in (0x15E, 0x15F):
                continue                                  # the skill and level, after the loop
            out[stat] = value
        return out


def emu_signed(word):
    """A 32-bit word as signed."""
    word &= 0xFFFFFFFF
    return word - 0x100000000 if word & 0x80000000 else word


def cases(count, seed):
    """Random aurastat sets: repeats, zeros, ids 0 and -1, values about the floors."""
    rng = random.Random(seed)
    for _ in range(count):
        stats = [rng.choice(STATS + (0, -1)) for _ in range(6)]
        values = [rng.choice((0, -90, -60, -50, -49, -20, -1, 1, 25, 100, rng.randint(-200, 200))) for _ in range(6)]
        floor = rng.choice((-50, -25, -90, 0, -100, 20))
        yield stats, values, floor


def check(rig, mutation=None):
    """Cases where game.exe and the model differ."""
    return [(case, got, want) for case in cases(3000, 1)
            if (got := rig.run(*case)) != (want := model(*case, mutation))]


def main():
    """Run the comparison, `inc`, or every mutation."""
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", nargs="?", default="check", choices=("check", "inc"))
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    rig = Rig()
    if args.mode == "inc":
        print("// Stock game.exe 1.14d, FUN_005cedc0's list; generated by tools/emu/aura_list.py inc.")
        print("// six stats, six values, the cold-effect floor, then the list's stat / value pairs by stat (-1 ends)")
        for stats, values, floor in cases(2000, 2):
            got = rig.run(stats, values, floor)
            pairs = [x for stat in sorted(got) for x in (stat, got[stat])]
            pairs += [-1, 0] * (7 - len(got))
            print("    { { " + ", ".join(map(str, stats)) + " }, { " + ", ".join(map(str, values)) + f" }}, {floor}, {{ "
                  + ", ".join(map(str, pairs)) + " } },")
        return 0
    wrong = check(rig)
    if wrong:
        for case, got, want in wrong[:10]:
            print(f"differ {case}: game.exe {got}, model {want}")
        sys.exit(f"{len(wrong)} of the cases differ")
    print("ok: 3000 FUN_005cedc0 cases, no difference")
    if args.mutation_check:
        for name in MUTATIONS:
            if not check(rig, name):
                sys.exit(f"mutation {name} was not caught")
            print(f"mutation {name}: failed as required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
