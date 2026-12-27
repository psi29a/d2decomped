# SPDX-License-Identifier: GPL-3.0-or-later
"""A rig for a skill function's oracle: game.exe's function runs, its callees are hooked and each call is logged.

Imported by the SkillNec.cpp / SkillAma.cpp oracles (necro_*.py, ama_*.py); not run by itself.

A hook is named by address with how its arguments arrive: "c" ECX, "d" EDX, "a" EAX, and a count of stack
words it pops. Each call appends (address, registers..., stack words...) to `log` and returns `answers[address]`
(a number, or a callable of the logged tuple).
"""
import struct

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

REGS = {"c": UC_X86_REG_ECX, "d": UC_X86_REG_EDX, "a": UC_X86_REG_EAX}
TABLES_PTR = 0x744304            # the loaded data tables' block
SKILL_STRIDE = 0x23c
SKILLS = 400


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
        result = self.e.call(address, *args, ecx=ecx, edx=edx, regs=regs, limit=200_000)
        if self.e.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return within budget")
        want = emu.STACK + emu.STACK_SIZE - 0x1000
        if (esp := self.e.mu.reg_read(UC_X86_REG_ESP)) != want:
            raise SystemExit(f"FUN_{address:08x} left the stack at {esp:08x}, not {want:08x}")
        return result

    def called(self):
        """The hooked addresses in call order."""
        return [entry[0] for entry in self.log]


def check(condition, message):
    """An oracle's check that `python -O` keeps."""
    if not condition:
        raise SystemExit(f"FAIL {message}")
