# SPDX-License-Identifier: GPL-3.0-or-later
"""A rig for a skill function's oracle: game.exe's function runs, its callees are hooked and each call is logged.

Imported by the SkillNec.cpp / SkillAma.cpp oracles (necro_*.py, ama_*.py); not run by itself.

A hook is named by address with how its arguments arrive: "c" ECX, "d" EDX, "a" EAX, and a count of stack
words it pops. Each call appends (address, registers..., stack words...) to `log` and returns `answers[address]`
(a number, or a callable of the logged tuple).
"""
import struct
import sys

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

REGS = {"c": UC_X86_REG_ECX, "d": UC_X86_REG_EDX, "a": UC_X86_REG_EAX}
TABLES_PTR = 0x744304            # the loaded data tables' block
SKILL_STRIDE = 0x23c
SKILLS = 400


def call(e, address, *args, ecx=0, edx=0, regs=None):
    """EAX of one call that must return within its budget, its `args` popped."""
    result = e.call(address, *args, ecx=ecx, edx=edx, regs=regs, limit=200_000)
    if e.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{address:08x} did not return within budget")
    want = emu.STACK + emu.STACK_SIZE - 0x1000
    if (esp := e.mu.reg_read(UC_X86_REG_ESP)) != want:
        raise SystemExit(f"FUN_{address:08x} left the stack at {esp:08x}, not {want:08x}")
    return result


def usage(*flags):
    """Refuse an argument that isn't one of `flags`."""
    unknown = sorted(set(sys.argv[1:]) - set(flags))
    if unknown:
        raise SystemExit(f"usage: {sys.argv[0]} {' '.join(f'[{flag}]' for flag in flags)}; not {unknown}")


class Rig:
    """game.exe with hooked callees; `hooks` maps address -> (registers, stack words)."""

    def __init__(self, hooks, exe=None):
        """Lay out the units and tables and set the hooks."""
        self.e = emu.Emu(exe)
        self.log = []
        self.answers = {}
        for address, (regs, stack) in hooks.items():
            self.e.hook(address, self._record(address, regs, stack), stack)

    def _record(self, address, regs, stack):
        """A hook that logs its arguments and gives the set answer."""
        def fn(e):
            """Log the call and give its answer."""
            entry = (address, *(e.mu.reg_read(REGS[name]) for name in regs), *(e.arg(i) for i in range(stack)))
            self.log.append(entry)
            answer = self.answers.get(address, 0)
            return (answer(entry) if callable(answer) else answer) & 0xffffffff
        return fn

    def skill_tables(self, skill):
        """A tables block whose Skills.txt has one zeroed row `skill`: the row's address."""
        e = self.e
        tables, rows = e.alloc(0x1000), e.alloc(SKILL_STRIDE * SKILLS)
        e.w32(TABLES_PTR, tables)
        e.w32(tables + 0xb98, rows)
        e.w32(tables + 0xba0, SKILLS)
        e.w32(tables + 0xbd4, 0x200)          # ItemStatCost rows
        e.w32(tables + 0xc4, 0x100)           # States rows
        e.w32(tables + 0xa80, 734)            # MonStats rows
        self.tables = tables
        return rows + SKILL_STRIDE * skill

    def half(self, address, value):
        """Write a 16-bit word."""
        self.e.mu.mem_write(address, struct.pack("<h", value))

    def words(self, address, count):
        """Read `count` dwords."""
        return [self.e.r32(address + 4 * i) for i in range(count)]

    def run(self, address, *args, ecx=0, edx=0, regs=None):
        """EAX of one call, the log cleared first; the callee must pop its `args`."""
        self.log = []
        return call(self.e, address, *args, ecx=ecx, edx=edx, regs=regs)

    def called(self):
        """The hooked addresses in call order."""
        return [entry[0] for entry in self.log]


def check(condition, message):
    """An oracle's check that `python -O` keeps."""
    if not condition:
        raise SystemExit(f"FAIL {message}")


class Walk:
    """One unit beside a player caster for the real walk (FUN_0056b7e0) and filter (FUN_0056b3e0).

    Set `kind` before a call: `enemy` (FUN_00554200's answer), `boss` (FUN_0063e9f0), `no_aura` (FUN_00457490),
    `melee` (FUN_00622c40) and `blocked` (FUN_0064e260, the line, mask 4). Hooked besides: the rooms (FUN_00619790,
    one holding the unit; FUN_0056b770 passes), positions (FUN_0045adf0 / FUN_0045ae20, FUN_006488c0 /
    FUN_00648900), undead and prime evil (no), the MonStats row, the room out of town (FUN_00620bb0 / FUN_0061ab00)
    and the game. Unit type at `unit` +0 (1 a monster, 0 a player), mode +0x10.
    """
    def __init__(self):
        """Lay out the caster, the unit and its room, and hook what the walk and filter ask."""
        self.e = e = emu.Emu()
        self.caster, self.unit, self.game = e.alloc(0x200), e.alloc(0x200), e.alloc(0x200)
        self.room, rooms, row, path = e.alloc(0x100), e.alloc(8), e.alloc(0x1a8), e.alloc(0x40)
        e.w32(self.unit, 1)
        e.w32(self.unit + 0x10, 1)                     # a living mode
        e.w32(self.unit + 0x2c, path)
        e.w32(self.unit + 0xc4, 0xc)                   # selectable and attackable (flags 0x80, 0x400)
        e.w32(self.room + 0x74, self.unit)
        e.w32(rooms, self.room)
        self.kind, self.taken = {}, 0

        def near(e):
            e.w32(e.arg(1), rooms)
            e.w32(e.arg(2), 1)
            return 0

        def take(_):
            self.taken += 1
            return 1

        def answer(name):
            return lambda e: self.kind.get(name, 0)

        e.hook(0x620bb0, lambda e: self.room, 1)
        e.hook(0x619790, near, 3)
        e.hook(0x56b770, lambda e: 1, 0)
        e.hook(0x45adf0, lambda e: 10, 0)
        e.hook(0x45ae20, lambda e: 20, 0)
        e.hook(0x6488c0, lambda e: 11, 1)
        e.hook(0x648900, lambda e: 20, 1)
        e.hook(0x63e990, lambda e: 0, 1)
        e.hook(0x63e9f0, answer("boss"), 2)
        e.hook(0x63edc0, lambda e: 0, 1)
        e.hook(0x457490, answer("no_aura"), 0)
        e.hook(0x451f80, lambda e: row, 0)
        e.hook(0x61ab00, lambda e: 0, 1)
        e.hook(0x554010, lambda e: self.game, 0)
        e.hook(0x554200, answer("enemy"), 1)
        e.hook(0x622c40, answer("melee"), 3)
        e.hook(0x64e260, answer("blocked"), 4)
        self.callback = e.alloc(0x10)
        e.hook(self.callback, take, 0)
