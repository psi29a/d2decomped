#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004117a0 (storm_mem_error_report) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python storm_mem_error_report.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004117a0

FUN_004117a0 is the Storm memory error report chat-ignorelist.md documents
("Cited from the decompile; no oracle run" until this file). Two stack words —
the source-module string at `[EBP+8]` and an integer (line/kind) at `[EBP+0xc]`
— plus an incoming ESI holding Storm's error code (`ret 8`). It pushes ESI into
FUN_0041c340, the last-error setter (stores the code in DAT_007790f4 and calls
the import at [DAT_006cc2e4], `ret 4` — the pattern option_slot_get.py hooks),
then, only when the gate word DAT_007784c0 is non-zero, calls the error reporter
FUN_0041caf0 (`ret 0x18`, source-error-detail.md "Stack 6") with six words:
the code, the source string, the integer, then 0, 1 and 1. The reporter's answer
comes back in EAX; the skip path answers whatever the setter hook left (0 here).
Callers per XrefsTo of 2026-12-17: thirteen sites in nine functions — SMemFree
passes ("SMemFree()", -1) with codes such as 0x8510007d in ESI, the block-validity
checks in FUN_00411910 pass saved registers and their own codes; none of the
nine has a names.tsv row for the call site beyond chat-ignorelist.md.

The oracle hooks both callees (the setter records its code word and performs
its visible store, so DAT_007790f4 can be checked afterwards; the reporter
records its six words and answers with a random value), sets the gate and a
decoy global per case, and compares the recorded tuples, EAX, ESI, ESP,
RET_MAGIC, both globals unchanged and the stored code word. Fixed cases walk
the reporting path, the skip path with the decoy set the other way, zeroed
arguments and a second reporting shape; random cases draw codes, lines and
gates over their ranges. Mutants drop the gate, forward the wrong first
reporter word, swap source with line, zero either trailing flag, read the
decoy global as the gate, or skip the setter's store.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4117A0
CODE_SETTER = 0x41C340                     # Storm's last error: DAT_007790f4 + the import
REPORTER = 0x41CAF0                        # the six-word error reporter, ret 0x18
GATE = 0x7784C0                            # the report gate word
DECOY = 0x7784C4                           # "Debug Memory" next to it, not read here
CODE_WORD = 0x7790F4                       # where the setter stores the code
SOURCE_SIZE = 32                           # the source string block plus slack


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 13 + 7) & 0x7E) | 1 for i in range(size))   # no NUL, no zero byte


def entry_stack():
    """The ESP machine.call leaves FUN_004117a0 at (its two argument words are cleaned by ret 8)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class World:
    """One machine plus what the hooks saw; state cleared per run."""

    def __init__(self, machine):
        self.machine = machine
        self.codes = []                    # the word FUN_0041c340 was called with
        self.reports = []                  # each six-word tuple of the reporter call
        self.case = None
        self.prev_code = 0
        machine.hook(CODE_SETTER, self._setter, 1)   # it pops its one word
        machine.hook(REPORTER, self._reporter, 6)    # six words, ret 0x18

    def _setter(self, e):
        code = e.arg(0)
        self.codes.append(code)
        self.machine.w32(CODE_WORD, code & 0xFFFFFFFF)   # the store the real one performs
        return 0                                        # the caller reads nothing

    def _reporter(self, e):
        self.reports.append((e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5)))
        return self.case.answer

    def reset(self, case):
        self.case = case
        self.codes = []
        self.reports = []
        self.prev_code = self.machine.r32(CODE_WORD)
        self.machine.w32(GATE, case.gate)
        self.machine.w32(DECOY, case.decoy)
        case.arm(self.machine)


def source_block(machine):
    text = random.choice(SOURCES).encode() + b"\0"
    block = machine.alloc(SOURCE_SIZE)
    machine.mu.mem_write(block, text + pattern(SOURCE_SIZE - len(text)))
    return block


SOURCES = ("SMemFree()", "SMemAlloc()", "SMemRealloc()", "TestMod()")


def simulate(case, claim=None):
    """The model: which calls happen and with which words."""
    gate = case.decoy if claim == "gate_reads_decoy_global" else case.gate
    if not gate or claim == "gate_dropped":
        return [], 0
    code, source, line = case.code, case.source, case.line
    if claim == "code_not_forwarded":
        code = 0
    report = (code, source, line, 0, 1, 1)
    if claim == "source_and_line_swapped":
        report = (report[0], line, source, *report[3:])
    elif claim == "allow_continue_zeroed":
        report = (*report[:4], 0, report[5])
    elif claim == "exit_code_zeroed":
        report = (*report[:5], 0)
    return [report], case.answer


def verify(machine, world, case, claim=None):
    """One real call against the model."""
    world.reset(case)
    want_reports, want_eax = simulate(case, claim)
    diffs = []
    answer = machine.call(ADDR, case.source, case.line, limit=200, regs={"ESI": case.code})
    mu = machine.mu
    if world.codes != [case.code]:
        diffs.append(f"the setter saw {show(world.codes)}, the model wants [{case.code:#x}]")
    if world.reports != want_reports:
        diffs.append(f"the reporter got {show(world.reports)}, the model wants {show(want_reports)}")
    if answer != (want_eax & 0xFFFFFFFF):
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_eax & 0xFFFFFFFF:#x}")
    if mu.reg_read(UC_X86_REG_ESI) != case.code & 0xFFFFFFFF:
        diffs.append(f"ESI left at {mu.reg_read(UC_X86_REG_ESI):#x}, the model wants "
                     f"{case.code & 0xFFFFFFFF:#x} (the incoming code must survive)")
    left = mu.reg_read(UC_X86_REG_ESP)
    if left != entry_stack():
        diffs.append(f"ESP left at {left:#x}, the model wants {entry_stack():#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    stored = machine.r32(CODE_WORD)
    want_stored = world.prev_code if claim == "code_store_skipped" else case.code
    if stored != want_stored & 0xFFFFFFFF:
        diffs.append(f"DAT_007790f4 holds {stored:#x}, the model wants {want_stored & 0xFFFFFFFF:#x}")
    for name, addr in (("gate", GATE), ("decoy", DECOY)):
        got = machine.r32(addr)
        want = case.decoy if name == "decoy" else case.gate
        if got != want & 0xFFFFFFFF:
            diffs.append(f"{name} at {addr:#x} holds {got:#x}, the model wants {want & 0xFFFFFFFF:#x}")
    block = machine.read(case.source, SOURCE_SIZE)
    if block != case.raw_source:
        diffs.append("the source string block changed")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def show(values):
    def one(v):
        return "(" + ", ".join(f"{x & 0xFFFFFFFF:#x}" for x in v) + ")" if isinstance(v, tuple) \
            else f"{v & 0xFFFFFFFF:#x}"
    return "[" + ", ".join(one(v) for v in values) + "]"


class Case:
    """One call: the code, the source string, the line word and the two globals."""

    def __init__(self, machine, gate, decoy, code, line, answer):
        self.gate = gate & 0xFFFFFFFF
        self.decoy = decoy & 0xFFFFFFFF
        self.code = code & 0xFFFFFFFF
        self.line = line & 0xFFFFFFFF
        self.answer = answer
        self.source = source_block(machine)
        self.raw_source = machine.read(self.source, SOURCE_SIZE)

    def arm(self, machine):
        """Seed the source block; its bytes are only read by the reporter hook's record."""
        pass


def fixed_cases(machine):
    rng = random.Random(20261217)
    return [
        Case(machine, gate=1, decoy=0, code=0x8510007D, line=0x1234,      # the reporting path
             answer=rng.randrange(1, 1 << 30)),
        Case(machine, gate=0, decoy=1, code=0x85100057, line=7,           # skip path, decoy the other way
             answer=rng.randrange(1, 1 << 30)),
        Case(machine, gate=1, decoy=0, code=0, line=0,                     # zeroed arguments
             answer=rng.randrange(1, 1 << 30)),
        Case(machine, gate=1, decoy=0, code=0x8510007D, line=0xFFFFFFFF,   # another reporting shape
             answer=rng.randrange(1, 1 << 30)),
    ]


def random_cases(rng, machine, count):
    """Codes, lines and gates of other shapes."""
    cases = []
    for _ in range(count):
        gated = bool(rng.randrange(5))                                   # the report path most of the time
        code = rng.choice((0, 0x8510007D, rng.getrandbits(32)))
        line = rng.choice((0, -1 & 0xFFFFFFFF, rng.getrandbits(31)))
        cases.append(Case(machine, gate=1 if gated else 0, decoy=rng.randrange(2),
                          code=code, line=line, answer=rng.randrange(1, 1 << 30)))
    return cases[:count]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: code {case.code:#x}, line {case.line:#x}: {exc}") from exc
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} storm_mem_error_report")
    if args.mutation_check:
        for claim in ("gate_dropped", "code_not_forwarded", "source_and_line_swapped",
                      "allow_continue_zeroed", "exit_code_zeroed", "gate_reads_decoy_global",
                      "code_store_skipped"):
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{ADDR:08x}.{claim}")
            print(f"caught FUN_{ADDR:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()