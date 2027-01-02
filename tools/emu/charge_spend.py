# SPDX-License-Identifier: GPL-3.0-or-later
"""A cast from an item's charges spends one (FUN_0056bec0), run by game.exe 1.14d's own code.

    D2_MPQ_DIR=/path/to/data uv run python charge_spend.py [--mutation-check] [--inc > ../../tests/charge_spend_cases.inc]

FUN_0056bec0(ECX game, EDX the skill node, EAX the holding item's id; the unit on the stack, `ret 4`) finds
the item, asks the node's skill and level, looks the charged entry up on the item and rewrites stat 204 at
(skill << [data tables + 0xc6c]) + (level & [+0xc70]): max << 8 | left - 1. Those two words are the ones
game.exe's own loader left (skill_tips.boot). Each case's `key` is the layer it wrote or read, which
tests/test_charge_spend.cpp puts in d2d's item property before calling d2d::game::use_charge.
Hooked (inputs and side effects, not the claim): FUN_00552f60 (the item by its id), FUN_00643ce0 (the node's
skill), FUN_006442a0 (its level), FUN_0065c820 (the entry's lookup: the charges left and the list that holds
it), FUN_00625d00 (the stat's value), FUN_00627220 (its write, recorded), FUN_005531c0 and FUN_0053d130 (the
client told). --mutation-check patches the body's bytes four ways; each must change an answer.
"""
# gaps-runs: 0056bec0
import random
import sys

import skill_tips

SPEND = 0x56bec0
GAME, NODE, UNIT, ITEM, LIST = 0x1000, 0x2000, 0x3000, 0x4000, 0x5000
STAT = 204
# {what: (address, the bytes there, the mutant's)}
MUTANTS = {
    "two charges spent": (0x56bf61, "83ef01", "83ef02"),
    "none left goes under zero": (0x56bf73, "83e901", "909090"),
    "left not held to the max": (0x56bf7a, "7c02", "eb02"),
    "a max of 255 refused": (0x56bf64, "81f9fe000000", "81f9fd000000"),
}


def cases():
    """(skill, level, value, item there, entry found) for both sides of each test the body makes."""
    edges = [(skill, level, most << 8 | left, 1, 1)
             for skill, level in ((36, 1), (54, 2), (300, 40), (1, 63))
             for most in (0, 1, 2, 3, 10, 254, 255)
             for left in (0, 1, 2, 3, 10, 254, 255)]
    edges += [(36, 3, 10 << 8 | 5, there, found) for there in (0, 1) for found in (0, 1)]
    rng = random.Random(1)
    edges += [(rng.randrange(1, 357), rng.randrange(1, 64), rng.randrange(256) << 8 | rng.randrange(256),
               int(rng.random() < 0.9), int(rng.random() < 0.9)) for _ in range(120)]
    return edges


class Rig:
    """FUN_0056bec0 with its lookups and sends hooked, one case at a time."""
    def __init__(self):
        """Boots game.exe's skill tables and hooks the callees the docstring above names."""
        e = self.e = skill_tips.boot()
        self.case, self.key, self.written = None, None, None
        e.hook(0x552f60, lambda _e: ITEM if self.case[3] else 0, 1)
        e.hook(0x643ce0, lambda _e: self.case[0], 3)
        e.hook(0x6442a0, lambda _e: self.case[1], 3)
        e.hook(0x65c820, self.lookup, 5)
        e.hook(0x625d00, self.read, 3)
        e.hook(0x627220, self.write, 5)
        e.hook(0x5531c0, lambda _e: 0x6000, 1)
        e.hook(0x53d130, lambda _e: 0, 4)

    def lookup(self, e):
        """FUN_0065c820(item, skill, level, &left, &list): the entry's charges left and its list."""
        item, skill, level = e.arg(0), e.arg(1), e.arg(2)
        if (item, skill, level) != (ITEM, self.case[0], self.case[1]):
            raise SystemExit(f"lookup asked {item:x} {skill} {level} for {self.case}")
        if not self.case[4]:
            return 0
        e.w32(e.arg(3), self.case[2] & 0xff)
        e.w32(e.arg(4), LIST)
        return 1

    def read(self, e):
        """FUN_00625d00(list, stat, layer)."""
        if (e.arg(0), e.arg(1)) != (LIST, STAT):
            raise SystemExit(f"read {e.arg(0):x} stat {e.arg(1)}")
        self.key = e.arg(2)
        return self.case[2]

    def write(self, e):
        """FUN_00627220(list, stat, value, layer, item)."""
        if (e.arg(0), e.arg(1), e.arg(3), e.arg(4)) != (LIST, STAT, self.key, ITEM) or self.written is not None:
            raise SystemExit(f"write {[e.arg(i) for i in range(5)]} after layer {self.key}")
        self.written = e.arg(2)
        return 0

    def run(self, case):
        """(layer asked or -1, answer, value written or -1)."""
        self.case, self.key, self.written = case, None, None
        answer = self.e.call(SPEND, UNIT, ecx=GAME, edx=NODE, regs={"eax": 77}, require_return=True)
        if (answer == 1) != (self.written is not None):
            raise SystemExit(f"{case}: answered {answer}, wrote {self.written}")
        return (-1 if self.key is None else self.key, answer, -1 if self.written is None else self.written)


def main():
    """Runs the cases, then writes the fixture or checks the mutants."""
    if set(sys.argv[1:]) - {"--mutation-check", "--inc"}:
        sys.exit(__doc__)
    rig = Rig()
    every = cases()
    got = [rig.run(case) for case in every]
    spent = sum(answer for _, answer, _ in got)
    if not 0 < spent < len(got):
        sys.exit(f"charge_spend: {spent} of {len(got)} spent: the sweep checks nothing")
    if "--inc" in sys.argv:
        tables = rig.e.r32(0x744304)
        shift, mask = rig.e.r32(tables + 0xc6c), rig.e.r32(tables + 0xc70)
        print("// Stock game.exe 1.14d; generated by tools/emu/charge_spend.py (FUN_0056bec0).")
        print("// { skill, level, layer, value, item there, entry found, spent, value after }")
        print("inline constexpr Case kCases[] = {")
        for (skill, level, value, there, found), (_, answer, written) in zip(every, got, strict=True):
            layer = (skill << shift) + (mask & level)
            print(f"    {{ {skill}, {level}, {layer}, {value}, {there}, {found}, {answer}, {value if written < 0 else written} }},")
        print("};")
        for (skill, level, *_), (key, *_) in zip(every, got, strict=True):
            if key >= 0 and key != (skill << shift) + (mask & level):
                sys.exit(f"charge_spend: layer {key} for skill {skill} level {level}")
        return
    print(f"ok: {len(got)} casts from charges, {spent} spent")
    if "--mutation-check" not in sys.argv:
        return
    for what, (address, was, mutant) in MUTANTS.items():
        old, new = bytes.fromhex(was), bytes.fromhex(mutant)
        if rig.e.read(address, len(old)) != old:
            sys.exit(f"charge_spend: {address:#x} is not {was}")
        rig.e.mu.mem_write(address, new)
        rig.e.mu.ctl_remove_cache(address, address + len(new))
        differ = sum(rig.run(case) != want for case, want in zip(every, got, strict=True))
        rig.e.mu.mem_write(address, old)
        rig.e.mu.ctl_remove_cache(address, address + len(old))
        if not differ:
            sys.exit(f"charge_spend: mutant not caught: {what}")
        print(f"caught: {what} ({differ} cases)")


if __name__ == "__main__":
    main()
