# SPDX-License-Identifier: GPL-3.0-or-later
"""A knockback's chance by its target, as the oracle: Psychic Hammer's do
(FUN_005d3140) and Dragon Talon's (FUN_005d5a30), SkillAss.cpp.

    uv run python knockback_chance.py game 20000 7 > g.txt        # cases and game.exe's answers
    ../../build/tests/test_knockback_chance g.txt                 # d2d's on the same cases
    uv run python knockback_chance.py inc 600 1 > ../../tests/knockback_chance_cases.inc

Both are fastcall (game in ECX, the caster in EDX; skill id and level on
the stack). Each reads the target's level twice (FUN_00625480 stat 0xc),
then the calc for the chance by the target: Skills.txt calc4 (record
+0x144) for a player or a hireling (FUN_0063ee90: classes 0x10f, 0x152,
0x167, 0x230, 0x231), calc3 (+0x140) for a MonStats boss (+0xc & 0x40,
FUN_0063e9f0), calc2 (+0x13c) for monster data +0x16 & 8 (FUN_005a0180),
else calc1 (+0x138); Talon's last kick takes 100 there instead. A chance
above 0 draws rand(100) on the caster's seed (+0x20; Talon through
FUN_0045c390) and knocks back below it. Talon decides only on its last
kick (the skill's param1, FUN_006444a0, counted down to 0).

Hooked: the target (FUN_00553540), the stat reads, the calc (FUN_00646ca0:
each calc column holds a marker, the hook answers the case's chance for
it and records the level it was asked at), the damage plumbing and the
kick (FUN_005d5880, whose fifth argument is the knockback). The type,
boss and flag tests and the seed draws run for real.

A case line is `kind class boss flags slvl level kicks low high c1 c2 c3 c4`
(kind 0 a player, 1 a monster); `game` appends, for Psychic Hammer then
Dragon Talon, `calc level knockback low_after high_after` (calc 1..4, 0 none).
"""
import random
import struct
import sys

from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_ESP

import emu

HAMMER, TALON = 0x5D3140, 0x5D5A30
SKILL, MARK = 33, 0x7000
HIRELINGS = (0x10F, 0x152, 0x167, 0x230, 0x231)


def stack(e, k):
    return e.r32(e.mu.reg_read(UC_X86_REG_ESP) + 4 * k)


class Harness:
    def __init__(self):
        e = self.e = emu.Emu()
        tables, skills, monstats = e.alloc(0x1000), e.alloc(0x23C * (SKILL + 1)), e.alloc(0x1A8 * 0x240)
        e.w32(0x744304, tables)
        e.w32(tables + 0xB98, skills)
        e.w32(tables + 0xBA0, SKILL + 1)
        e.w32(tables + 0xA78, monstats)
        e.w32(tables + 0xA80, 0x240)
        self.record, self.monstats = skills + 0x23C * SKILL, monstats
        for k in range(4): e.w32(self.record + 0x138 + 4 * k, MARK + k + 1)
        self.caster, self.target = e.alloc(0x100), e.alloc(0x100)
        self.data = e.alloc(0x40)
        self.skill = e.alloc(0x40)
        self.asked, self.kick = [], []
        stats = {0xC: lambda: self.level, 6: lambda: 0x5000}
        e.hook(0x5D30F0, lambda _e: 1, 2)
        e.hook(0x553540, lambda _e: self.target, 2)
        e.hook(0x625480, lambda _e: stats[stack(e, 2)](), 3)
        e.hook(0x646CA0, self.calc, 4)
        e.hook(0x57E240, lambda _e: 0, 2)
        e.hook(0x57C6C0, lambda _e: 0, 3)
        e.hook(0x57CEE0, self.landed, 2)
        e.hook(0x57D690, lambda _e: 0, 0)
        e.hook(0x5D5220, lambda _e: 0, 1)
        e.hook(0x57D4F0, lambda _e: 0, 2)
        e.hook(0x620250, lambda _e: self.skill, 1)
        e.hook(0x6444A0, lambda _e: self.kicks, 1)
        e.hook(0x644560, lambda _e: 0, 2)
        e.hook(0x5D5880, lambda _e: self.kick.append(stack(e, 5)) or 0, 5)
        e.hook(0x56E210, lambda _e: 0, 0)

    def calc(self, e):
        assert stack(e, 1) == self.caster and stack(e, 3) == SKILL
        column = stack(e, 2) - MARK
        self.asked.append((column, struct.unpack("<i", struct.pack("<I", stack(e, 4)))[0]))
        return self.chances[column - 1] & 0xFFFFFFFF

    def landed(self, e):
        self.flags = struct.unpack("<H", e.mu.mem_read(e.mu.reg_read(UC_X86_REG_EBP) - 0x78, 2))[0]
        return 0

    def run(self, case):
        e = self.e
        kind, cls, boss, flags, slvl, self.level, self.kicks, low, high, *self.chances = case
        for unit in (self.caster, self.target): e.mu.mem_write(unit, bytes(0x100))
        e.w32(self.target, kind)
        e.w32(self.target + 4, cls)
        e.w32(self.target + 0x14, self.data)
        e.mu.mem_write(self.data + 0x16, struct.pack("<H", flags))
        e.mu.mem_write(self.monstats + 0x1A8 * cls + 0xC, bytes([0x40 if boss else 0]))
        e.w32(self.caster, 0)
        out = []
        for start in (HAMMER, TALON):
            e.w32(self.caster + 0x20, low)
            e.w32(self.caster + 0x24, high)
            self.asked, self.kick, self.flags = [], [], None
            e.call(start, SKILL, slvl & 0xFFFFFFFF, ecx=e.alloc(0x10), edx=self.caster)
            assert len(self.asked) <= 1
            column, level = self.asked[0] if self.asked else (0, 0)
            if start == HAMMER:
                assert self.flags is not None and self.flags & 1
                knockback = int(bool(self.flags & 8))
            else:
                assert len(self.kick) == 1
                knockback = self.kick[0]
            out += [column, level, knockback, e.r32(self.caster + 0x20), e.r32(self.caster + 0x24)]
        return out


def cases(count, seed):
    rng = random.Random(seed)
    for _ in range(count):
        kind = rng.choice((0, 1, 1, 1, 1))
        cls = rng.choice(HIRELINGS) if kind == 1 and rng.random() < 0.2 else rng.randrange(0x200)
        boss = int(rng.random() < 0.3)
        flags = rng.choice((0, 0, 1, 2, 1 | 8, 1 | 4 | 8, 0x10, 2 | 8, rng.randrange(1 << 16)))
        slvl = rng.choice((rng.randrange(1, 40), rng.randrange(-3, 3), rng.randrange(1, 100)))
        level = rng.randrange(0, 100)
        kicks = rng.choice((1, 1, 1, 2, 3))
        chances = [rng.choice((-5, 0, 1, 50, 99, 100, 150, rng.randrange(101))) for _ in range(4)]
        yield [kind, cls, boss, flags, slvl, level, kicks, rng.randrange(1 << 32), rng.choice((666, rng.randrange(1 << 32))), *chances]


def main():
    mode, count, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    harness = Harness()
    rows = [case + harness.run(case) for case in cases(count, seed)]
    if mode == "game":
        for row in rows: print(*row)
        return
    print(f"// Stock game.exe 1.14d, FUN_005d3140 and FUN_005d5a30; generated by tools/emu/knockback_chance.py (inc {count} {seed}).")
    print("// kind, class, boss, flags, slvl, level, kicks, seed low, high, calc1..4; then per skill (Psychic Hammer, Dragon Talon):")
    print("// the calc read (0 none), its level, knockback, the caster's seed after")
    for row in rows:
        head = ", ".join(str(v) for v in row[:7])
        seeds = f"0x{row[7]:08x}u, 0x{row[8]:08x}u"
        chances = ", ".join(str(v) for v in row[9:13])
        sides = [row[13:18], row[18:23]]
        tail = ", ".join(f"{{ {r[0]}, {r[1]}, {r[2]}, 0x{r[3]:08x}u, 0x{r[4]:08x}u }}" for r in sides)
        print(f"    {{ {head}, {seeds}, {{ {chances} }}, {tail} }},")


if __name__ == "__main__":
    main()
