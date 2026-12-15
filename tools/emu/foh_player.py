# SPDX-License-Identifier: GPL-3.0-or-later
"""1.14d Fist of the Heavens do 80 and hit 22 with a type-0 target.

Synthetic skill row and unit lookup. Record launch, target setters and
overlay. The existing hit oracle intercepts damage at the record builder.
"""
from dataclasses import replace

from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_EIP

import emu
from fist_of_heavens import CASES, SKILL_FOH, FohOracle


def cast(kind):
    e = emu.Emu()
    tables, game, owner, target, missile = (e.alloc(0x1000) for _ in range(5))
    rows = e.alloc(0x23c * (SKILL_FOH + 1))
    e.w32(0x744304, tables)
    e.w32(tables + 0xb98, rows)
    e.w32(tables + 0xba0, SKILL_FOH + 1)
    e.w32(tables + 0xbc0, 100)
    e.w32(rows + SKILL_FOH * 0x23c + 0x4e, 22)
    if kind is not None:
        e.w32(target, kind)
        e.w32(target + 12, 42)
    e.stub(50, {0x5d3cf0: 0})
    e.stub(target if kind is not None else 0, {0x553540: 2})
    e.stub(95, {0x45adf0: 0})
    e.stub(102, {0x45ae20: 0})
    calls = []

    def make(m):
        args = m.mu.reg_read(UC_X86_REG_EDX)
        calls.append((m.r32(args + 20), m.r32(args + 24)))
        return missile

    e.hook(0x59fa30, make, 0)
    e.hook(0x64a710, lambda m: calls.append((m.arg(0), m.arg(1))) or 0, 2)
    e.hook(0x64a760, lambda m: calls.append((m.arg(0), m.arg(1))) or 0, 2)
    e.hook(0x621e40, lambda m: calls.append((m.arg(0), m.arg(1))) or 0, 3)
    result = e.call(0x5d0670, SKILL_FOH, 1, ecx=game, edx=owner)
    assert e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    assert result == int(kind is not None)
    expected = [] if kind is None else [(95, 102), (missile, kind), (missile, 42), (target, 22)]
    assert calls == expected, calls


def hit(distance):
    oracle = FohOracle()
    e = oracle.e
    seen = []

    def resolve(m):
        seen.append((m.mu.reg_read(UC_X86_REG_EDX), m.arg(0)))
        unit = oracle.case_state["target_addr"]
        m.w32(unit, 0)
        return unit

    e.stub(0, {0x64a730: 1})
    e.hook(0x552f60, resolve, 1)
    base = CASES[0]
    result = oracle.run(replace(base, mons=(replace(base.mons[0], dx=distance), *base.mons[1:])))
    assert e.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    assert seen == [(0, 42)], seen
    # The undead test only filters monsters. A hostile player in range
    # also gets a bolt. Lightning follows the id outside the burst radius.
    assert result == (1, 13 if distance < 20 else 12), result


if __name__ == "__main__":
    for unit_type in (None, 0, 1):
        cast(unit_type)
    hit(1)
    hit(30)
    print("Fist of the Heavens: 3 casts and 2 player impacts passed")
