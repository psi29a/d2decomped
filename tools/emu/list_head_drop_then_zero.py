#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00540f30: drop the event list behind a unit's head word, then zero the word.

    cd tools/emu && .venv/bin/python list_head_drop_then_zero.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x540f30 0x540f60`, re-run 2026-12-17) is: fastcall,
ECX a pointer a0 and EDX a unit pointer a1, no stack word. It saves ESI/EDI,
loads a1 into ESI and a0 into EDI, calls `FUN_00553980` at 0x553980 (the
null-safe head getter, collision.md batch 29: unit+0xdc or 0) on the unit; only
when that answer is non-zero does it forward (a0 in ECX, a1 in EDX) to
`owner_event_list_drop` `FUN_00540ee0` (game-frontier.md, bare `ret`, its answer
ignored). It then pops both registers and tail-calls `FUN_00553970` at 0x553970
with (a1, 0) — the setter that writes unit+0xdc = list unless the unit is null
(re-read 2026-12-17: `test ecx,ecx; jz; mov [ecx+0xdc],edx`, bare `ret`).
So the head word ends at 0 on both paths. Its five callers (XrefsTo
2026-12-17: FUN_005348c0, FUN_0054f5d0, FUN_00555d20, FUN_00574250,
FUN_0059f8a0) pass (a pointer in ECX, a unit in EDX); two call sites read,
0x53493d and 0x59f8c4, confirmed by disasm. Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x540f30 0x540f60 /tmp/d.txt

# gaps-runs: 00540f30
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "head_gate_dropped",
    "drop_args_swapped",
    "tail_head_not_zeroed",
    "tail_args_swapped",
    "edi_restore_dropped",
    "esi_restore_dropped",
    "drop_answer_returned_early",
    "tail_cleans_a_word",
)

FUNC = 0x540F30
NAME = "list_head_drop_then_zero"
HEAD_GET = 0x553980                              # unit+0xDC getter, collision.md batch 29
DROP = 0x540EE0                                  # owner_event_list_drop, game-frontier.md
TAIL_SET = 0x553970                              # unit+0xDC setter, collision.md batch 29
HEAD_OFFSET = 0xDC                               # the head word inside the unit block
BLOCK_SIZE = 0x140                               # a unit-block copy with slack around +0xDC
ENTRY_FLAGS = (0x1234, 0, 0xFFFF)                # what the getter can answer
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 23 + 5) & 0xFF) for i in range(size))


SENTINEL = pattern(4)


def entry_stack():
    """The ESP machine.call leaves FUN_00540f30 at (the return word below it)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class World:
    """The rig: the three callees hooked, each answering with its own random value."""

    def __init__(self, machine):
        self.machine = machine
        self.head_calls = []
        self.drop_calls = []
        self.tail_calls = []
        self.case = None
        machine.hook(HEAD_GET, self.on_head_get, 0)
        machine.hook(DROP, self.on_drop, 0)
        machine.hook(TAIL_SET, self.on_tail_set, 0)     # the real setter guards ECX != 0

    def reset(self, case):
        self.head_calls = []
        self.drop_calls = []
        self.tail_calls = []
        self.case = case
        case.arm(self.machine)

    def on_head_get(self, machine):
        self.head_calls.append((machine.mu.reg_read(UC_X86_REG_ECX),))
        return self.case.head

    def on_drop(self, machine):
        self.drop_calls.append((machine.mu.reg_read(UC_X86_REG_ECX),
                                machine.mu.reg_read(UC_X86_REG_EDX)))
        return self.case.drop_answer

    def on_tail_set(self, machine):
        unit = machine.mu.reg_read(UC_X86_REG_ECX)
        value = machine.mu.reg_read(UC_X86_REG_EDX)
        self.tail_calls.append((unit, value))
        if unit:                                     # the real store only for a real unit
            self.machine.w32(unit + HEAD_OFFSET, value & 0xFFFFFFFF)
        return self.case.tail_answer


def show(calls):
    return "[" + ", ".join("(" + ", ".join(f"{v:#x}" for v in call) + ")"
                           for call in calls) + "]"


def simulate(case, claim=None):
    """The model: which calls happen and with which words."""
    head_calls = [(case.unit,)]
    drop_calls = []
    tail_value = 0 if claim != "tail_head_not_zeroed" else case.head
    gated = case.head != 0
    if gated or claim == "head_gate_dropped":
        first, second = (case.game, case.unit)
        if claim == "drop_args_swapped":
            first, second = second, first
        drop_calls.append((first, second))
    if claim == "drop_answer_returned_early" and gated:
        return head_calls, drop_calls, []            # the answer leaves without the tail
    tail_unit = case.unit
    if claim == "tail_args_swapped":
        tail_unit, tail_value = tail_value, tail_unit
    return head_calls, drop_calls, [(tail_unit, tail_value)]


def verify(machine, world, case, claim=None):
    """One real call against the model."""
    world.reset(case)
    want_head, want_drop, want_tail = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, ecx=case.game, edx=case.unit, limit=CALL_LIMIT,
                          regs={"EBX": case.ebx_value, "ESI": case.entry_esi, "EDI": case.entry_edi})
    mu = machine.mu
    if world.head_calls != want_head:
        diffs.append(f"the getter saw {show(world.head_calls)}, the model wants {show(want_head)}")
    if world.drop_calls != want_drop:
        diffs.append(f"the drop got {show(world.drop_calls)}, the model wants {show(want_drop)}")
    if world.tail_calls != want_tail:
        diffs.append(f"the setter got {show(world.tail_calls)}, the model wants {show(want_tail)}")
    want_answer = (case.drop_answer if claim == "drop_answer_returned_early" else case.tail_answer) \
        if want_tail or claim == "drop_answer_returned_early" else 0
    if answer != want_answer & 0xFFFFFFFF:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    # The saved registers come back as the incoming ones; a dropped POP would leave
    # the internal value (a1 in ESI from `mov esi,edx`, a0 in EDI from `mov edi,ecx`).
    for name, register, want in (("EBX", UC_X86_REG_EBX, case.ebx_value),
                                 ("EDI", UC_X86_REG_EDI, case.game if claim == "edi_restore_dropped" else case.entry_edi),
                                 ("ESI", UC_X86_REG_ESI, case.unit if claim == "esi_restore_dropped" else case.entry_esi)):
        got = mu.reg_read(register)
        if got != want & 0xFFFFFFFF:
            diffs.append(f"{name} left at {got:#x}, the model wants {want & 0xFFFFFFFF:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (4 if claim == "tail_cleans_a_word" else 0)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    block = machine.read(case.unit, BLOCK_SIZE) if case.unit else b""
    if block:
        expected = bytearray(case.block)
        if case.unit:
            struct_offset = HEAD_OFFSET
            expected[struct_offset:struct_offset + 4] = (0).to_bytes(4, "little")
        got = bytes(block)
        want_bytes = bytes(expected)
        for index in range(0, len(got), 4):
            if got[index:index + 4] != want_bytes[index:index + 4]:
                diffs.append(f"the unit block changed at +{index:#x}: it holds "
                             f"{got[index:index + 4].hex()}, the model wants "
                             f"{want_bytes[index:index + 4].hex()}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def unit_block(machine):
    """A mapped block for one case: the unit pointer plus slack around +0xDC."""
    return machine.alloc(BLOCK_SIZE + 0x20)


class Case:
    """One call: the two pointers, the getter's answer and the two answers."""

    def __init__(self, machine, head, unit, game=0x20040000, drop_answer=1, tail_answer=1):
        self.head = head & 0xFFFFFFFF
        self.unit = unit & 0xFFFFFFFF
        self.game = game & 0xFFFFFFFF
        self.drop_answer = drop_answer
        self.tail_answer = tail_answer
        self.ebx_value = 0x20048000
        self.entry_esi = 0x30001000                # incoming values the saves must give back
        self.entry_edi = 0x30002000
        self.block = bytearray(pattern(BLOCK_SIZE))

    def arm(self, machine):
        """Seed the unit-block copy; +0xDC holds a stale head for the getter to replace."""
        if self.unit:
            machine.mu.mem_write(self.unit, bytes(self.block))
            machine.w32(self.unit + HEAD_OFFSET, self.head or 0x77777777)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    rng = random.Random(20261217)
    return [
        Case(machine, head=ENTRY_FLAGS[0], unit=unit_block(machine), game=0x2003F000,  # gated: drop then tail
             drop_answer=rng.randrange(1, 1 << 30), tail_answer=rng.randrange(1, 1 << 30)),
        Case(machine, head=0, unit=unit_block(machine), game=0x2003F000,               # null head: tail only
             drop_answer=rng.randrange(1, 1 << 30), tail_answer=rng.randrange(1, 1 << 30)),
        Case(machine, head=ENTRY_FLAGS[2], unit=unit_block(machine), game=7,           # a small a0, still gated
             drop_answer=rng.randrange(1, 1 << 30), tail_answer=rng.randrange(1, 1 << 30)),
        Case(machine, head=0, unit=0, game=0,                                          # null unit and null a0
             drop_answer=rng.randrange(1, 1 << 30), tail_answer=rng.randrange(1, 1 << 30)),
        Case(machine, head=ENTRY_FLAGS[1], unit=unit_block(machine),                   # boundary word: zero head
             game=0x2003F000, drop_answer=rng.randrange(1, 1 << 30),
             tail_answer=rng.randrange(1, 1 << 30)),
    ]


def random_cases(rng, machine, count):
    """Pointers, head words and answers of other shapes."""
    cases = []
    for _ in range(count):
        gated = bool(rng.randrange(5))                             # the gated path most of the time
        head = rng.randrange(1, 1 << 20) if gated else 0
        unit = unit_block(machine) if rng.randrange(9) else 0      # an occasional null unit
        cases.append(Case(machine, head=head, unit=unit,
                          game=rng.randrange(0x2000_0000, 0x2100_0000),
                          drop_answer=rng.randrange(1, 1 << 30),
                          tail_answer=rng.randrange(1, 1 << 30)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return f"head {case.head:#x}, unit {case.unit:#x}, game {case.game:#x}"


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
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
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
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from exc
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()