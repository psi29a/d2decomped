# SPDX-License-Identifier: GPL-3.0-or-later
"""May a skill take a point: FUN_006447d0 in stock game.exe 1.14d.

    uv run python skill_point_gate.py gen 20000 1 > cases.tsv
    uv run python skill_point_gate.py [--exe PATH] game cases.tsv > g.txt   # each case line + game.exe's answer
    ../../build/tests/test_skill_point_gate cases.tsv | diff g.txt -
    uv run python skill_point_gate.py inc g.txt > ../../tests/skill_point_gate_cases.inc   # the test's fixture (gen 2000 1)

FUN_006447d0(unit, id) is the character-level and prerequisite half of the
server's skill-point check (FUN_00549490, PlrMsg.cpp): 0 when the character
level (stat 0xc, FUN_00625480) is under FUN_00644750(unit, id), the row's
reqlevel (signed short +0x174) plus the unit's base level in the skill
(FUN_006439b0(unit, id, -1) +0x28, when it has an entry); then each of
reqskill1..3 (signed shorts +0x17e, +0x180, +0x182; negative for none) must
be a Skills row (FUN_0045c4b0), in the unit's skill list (FUN_006446c0) and
at base level 1 or more (FUN_006439b0 +0x28 for the first, FUN_006447b0 for
the other two). d2d's rules::can_learn is the port (its own max-level test
aside: the test gives it a max no case reaches).

Run for real: FUN_006447d0, FUN_00644750, FUN_0045c4b0, FUN_006447b0 and the
Skills rows they read (sgptDataTable 0x744304 pointed at a table of four rows
of 0x23c at +0xb98, the count at +0xba0). Hooked: FUN_00625480 (the level),
FUN_006439b0 (ECX the unit, EDX the id, the owner on the stack: a skill's
entry, or 0 when the unit has none) and FUN_006446c0 (EAX the unit, ESI the
row: 1 when the skill is in its list), from one table of what the unit has.

A case line is `seq clvl reqlevel req1 req2 req3 level0 level1 level2 level3`:
the target is skill 0, req1..3 its reqskills (-1 none, else a skill 0..3) and
levelN skill N's base level, -1 for no entry at all (not in the list). The
answer, 0 or 1, follows.
"""
import random
import sys

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI

import emu

DATA_TABLES = 0x744304
SKILL_ROWS, SKILL_COUNT, SKILL_ROW = 0xB98, 0xBA0, 0x23C
REQLEVEL, REQSKILLS = 0x174, (0x17E, 0x180, 0x182)
ROWS = 4


def s32(value):
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value >> 31 else value


def gen(count, seed):
    rng = random.Random(seed)
    for seq in range(count):
        if rng.random() < 0.8:                                    # play values: one point a level past reqlevel
            reqlevel = rng.choice((1, 6, 12, 18, 24, 30, rng.randint(1, 99)))
            points = rng.choice((-1, 0, 0, 1, 2, rng.randint(0, 20)))
            clvl = max(reqlevel + max(points, 0) + rng.randint(-3, 3), 0) if rng.random() < 0.7 else rng.randint(0, 99)
        else:                                                     # edges: the whole short, levels a byte holds
            reqlevel = rng.choice((-0x8000, -1, 0, 0x7FFF, rng.randint(-200, 200)))
            points = rng.choice((-1, 0, 255, rng.randint(0, 255)))
            clvl = rng.choice((0, 1, 99, 255, rng.randint(-0x10000, 0x10000), rng.randint(-(1 << 31), (1 << 31) - 1)))
        reqs = [rng.choice((-1, -1, 1, 2, 3, 0)) for _ in range(3)]
        levels = [points] + [rng.choice((-1, 0, 1, 1, 2, rng.randint(0, 255))) for _ in range(ROWS - 1)]
        print(seq, clvl, reqlevel, *reqs, *levels)


def game(path, exe=None):
    e = emu.Emu(exe=exe)
    unit, tables, rows = e.alloc(0x100), e.alloc(0xC00), e.alloc(ROWS * SKILL_ROW)
    entries = [e.alloc(0x40) for _ in range(ROWS)]
    e.w32(tables + SKILL_ROWS, rows)
    e.w32(tables + SKILL_COUNT, ROWS)
    e.w32(DATA_TABLES, tables)
    now = {}

    def level_stat(e):                                            # FUN_00625480(unit, stat, layer)
        return now["clvl"] if (e.arg(0), e.arg(1), e.arg(2)) == (unit, 0xC, 0) else 0

    def entry(e):                                                 # FUN_006439b0: ECX unit, EDX id, stack owner
        unit_in, skill, owner = e.mu.reg_read(UC_X86_REG_ECX), s32(e.mu.reg_read(UC_X86_REG_EDX)), s32(e.arg(0))
        if unit_in != unit or owner != -1 or not 0 <= skill < ROWS or now["levels"][skill] < 0: return 0
        return entries[skill]

    def listed(e):                                                # FUN_006446c0: EAX unit, ESI the row
        unit_in, row = e.mu.reg_read(UC_X86_REG_EAX), e.mu.reg_read(UC_X86_REG_ESI)
        skill, off = divmod(row - rows, SKILL_ROW)
        return int(unit_in == unit and off == 0 and 0 <= skill < ROWS and now["levels"][skill] >= 0)

    e.hook(0x625480, level_stat, 3)
    e.hook(0x6439B0, entry, 1)
    e.hook(0x6446C0, listed, 0)
    for line in open(path):
        seq, clvl, reqlevel, *rest = map(int, line.split())
        reqs, levels = rest[:3], rest[3:]
        now.update(clvl=clvl, levels=levels)
        e.mu.mem_write(rows, b"\0" * (ROWS * SKILL_ROW))
        e.mu.mem_write(rows + REQLEVEL, (reqlevel & 0xFFFF).to_bytes(2, "little"))
        for offset, req in zip(REQSKILLS, reqs):
            e.mu.mem_write(rows + offset, (req & 0xFFFF).to_bytes(2, "little"))
        for skill, level in enumerate(levels):
            e.w32(entries[skill] + 0x28, max(level, 0))
        answer = e.call(0x6447D0, unit, 0)
        print(seq, clvl, reqlevel, *reqs, *levels, answer)


def inc(path):
    print("// Stock game.exe 1.14d, FUN_006447d0; generated by tools/emu/skill_point_gate.py (gen 2000 1, game, inc).")
    print("// clvl, reqlevel, req1..3 (-1 none), level0..3 (-1 no entry), answer")
    for line in open(path):
        _, clvl, reqlevel, *rest = line.split()
        reqs, levels, answer = rest[:3], rest[3:3 + ROWS], rest[3 + ROWS]
        print(f"    {{ {clvl}, {reqlevel}, {{ {', '.join(reqs)} }}, {{ {', '.join(levels)} }}, {answer} }},")


def main():
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if len(args) == 3 and args[0] == "gen":
        gen(int(args[1]), int(args[2]))
    elif len(args) == 2 and args[0] == "game":
        game(args[1], exe)
    elif len(args) == 2 and args[0] == "inc":
        inc(args[1])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
