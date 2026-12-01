# SPDX-License-Identifier: GPL-3.0-or-later
"""A combat shrine's attack rating and the exchange shrines in stock game.exe 1.14d, for rules/world/shrines.cpp.

    uv run python shrine_stats.py                        # runs game.exe, checks the cases the test reads
    uv run python shrine_stats.py inc > ../../tests/shrine_stats_cases.inc
    uv run python shrine_stats.py --mutation-check       # a wrong answer must be caught

Run for real: 0x583840 with stat 0x13 (its 0x583740 and the rating's base
0x622560 too), 0x582940 and 0x5829a0. Hooked: the stat reads (0x625480,
0x625500), the stat adds (0x6272b0, logged), the mastery (0x645830), Attack's
node and record (0x6439b0, 0x644140: ToHit and LevToHit 0, as Skills.txt has
them) and the weapon with its type (0x63bef0, 0x62b400).
"""
import argparse
import random

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

THROWING_POTION = 0x26
CLASS_BYTES = 0xc4


def wrap(value):
    return (value + (1 << 31)) % (1 << 32) - (1 << 31)


def trunc(value, by):
    return -(-value // by) if value < 0 else value // by


class Rig:
    def __init__(self):
        e = self.e = emu.Emu()
        self.unit, self.item, self.node, self.record, self.ctx, self.args = (e.alloc(size) for size in (0x200, 0x100, 0x40, 0x240, 0x20, 0x20))
        self.classes, self.tables = e.alloc(7 * CLASS_BYTES), e.alloc(0x1000)
        e.w32(0x744304, self.tables)
        e.w32(self.tables + 0xbc4, self.classes)
        e.w32(self.tables + 0xbc8, 7)
        e.w32(self.unit + 0x60, self.ctx)
        self.stats, self.adds, self.mastery, self.type, self.armed = {}, [], 0, 0, 1

        def node(e):
            assert (e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)) == (self.unit, 0, 0xffffffff)   # Attack's, no item
            return self.node

        def mastery(e):
            assert [e.arg(index) for index in range(4)] == [self.unit, self.item if self.armed else 0, self.node, 0]
            return self.mastery

        def add(e):
            self.adds.append((e.arg(1), wrap(e.arg(2))))
            return 0
        e.hook(0x625480, lambda e: self.stats[e.arg(1)], 3)
        e.hook(0x625500, lambda e: self.stats[e.arg(1)], 3)
        e.hook(0x6272b0, add, 4)
        e.hook(0x645830, mastery, 4)
        e.hook(0x6439b0, node, 1)
        e.hook(0x644140, lambda e: self.record, 0)
        e.hook(0x63bef0, lambda e: self.item if self.armed else 0, 1)
        e.hook(0x62b400, lambda e: self.type, 1)

    def rating(self, to_hit, dexterity, factor, percent, mastery, potion, armed, share, character=3):
        e = self.e
        e.w32(self.unit, 0)
        e.w32(self.unit + 4, character)
        e.mu.mem_write(self.classes, bytes(7 * CLASS_BYTES))
        e.w32(self.classes + character * CLASS_BYTES + 0x3c, factor)
        self.stats = {0x13: to_hit, 2: dexterity, 0x77: percent}
        self.mastery, self.type, self.armed = mastery, THROWING_POTION if potion else 0x2c, armed
        answer = wrap(e.call(0x583840, 0x13, regs={"esi": self.unit, "ebx": share}))
        return answer

    def exchange(self, address, have, taken, given):
        self.stats = {6: have, 8: have}
        self.adds.clear()
        self.e.w32(self.ctx + 8, self.unit)
        self.e.w32(self.args + 4, taken)
        self.e.w32(self.args + 8, given)
        self.e.call(address, ecx=self.ctx, edx=self.args)
        moved = dict(self.adds)
        life_first = address == 0x582940
        assert [stat for stat, _ in self.adds] == ([6, 8] if life_first else [8, 6])
        return moved[6], moved[8]


def cases(rig, rng):
    for _ in range(1200):
        given = (rng.randrange(-200, 4000), rng.randrange(0, 500), rng.choice((5, -15, -10, 20, 15, 0)), rng.randrange(-50, 1500), rng.randrange(0, 400),
                 rng.randrange(2) if rng.random() < 0.3 else 0, rng.randrange(2) if rng.random() < 0.2 else 1, rng.choice((200, 100, 50, 0)))
        yield "rating", given, (rig.rating(*given),)
    for address, kind in ((0x582940, "life"), (0x5829a0, "mana")):
        for _ in range(400):
            given = (rng.randrange(25601, 1 << 21), rng.choice((50, 25, 10)), rng.choice((500, 100, 200)))
            yield kind, given, rig.exchange(address, *given)


def model(kind, given, wrong=None):
    if kind == "rating":
        to_hit, dexterity, factor, percent, mastery, potion, armed, share = given
        rating = 0 if potion and armed and wrong != "potion" else (dexterity - 7) * 5 + to_hit + factor
        rating += trunc(wrap(rating * (percent + mastery)), 100) + (0 if wrong == "factor" else factor)
        return (trunc(wrap(rating * share), 100),)
    have, taken, back = given
    moved = taken * have // 100 if kind == "mana" or wrong == "points" else (taken * (have >> 8) // 100) << 8
    return (-moved, back * moved // 100) if kind == "life" else (back * moved // 100, -moved)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", nargs="?", choices=("inc",))
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    rig = Rig()
    ran = list(cases(rig, random.Random(1)))
    if args.what == "inc":
        print("// Stock game.exe 1.14d, FUN_00583840 (stat 0x13), FUN_00582940 and FUN_005829a0;")
        print("// generated by tools/emu/shrine_stats.py inc.")
        for kind, note in (("rating", "tohit, dexterity, ToHitFactor, item_tohit_percent, mastery, potion, armed, Arg0; the tohit given"),
                           ("life", "life, Arg0, Arg1; life and mana added"), ("mana", "mana, Arg0, Arg1; life and mana added")):
            width = next(len(given) + len(answer) for found, given, answer in ran if found == kind)
            print(f"// {note}\nconstexpr std::array<int, {width}> k{kind.capitalize()}Cases[] = {{")
            for found, given, answer in ran:
                if found == kind:
                    print("    { %s }," % ", ".join(map(str, (*given, *answer))))
            print("};")
        return
    if args.mutation_check:
        for wrong in ("potion", "factor", "points"):
            assert any(model(kind, given, wrong) != answer for kind, given, answer in ran), wrong
        print("ok: 3 mutations caught")
        return
    bad = [case for case in ran if model(case[0], case[1]) != case[2]]
    for kind, given, answer in bad[:10]:
        print(kind, given, "game.exe", answer, "model", model(kind, given))
    print(f"ok: {len(ran)} cases" if not bad else f"{len(bad)} of {len(ran)} differ")
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
