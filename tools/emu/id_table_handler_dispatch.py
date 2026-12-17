#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044b190: dispatch buffer byte 0 (an id under 0x1a) to the table at 0x70ed00.

    cd tools/emu && .venv/bin/python id_table_handler_dispatch.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x44b190 0x44b1c0`, 2026-12-17) is: ECX a buffer,
EDX a count. EAX starts at 0; a null EDX (`test edx,edx; ja` over the body)
returns at once without reading anything. Otherwise it saves EBX, reads the
buffer's first byte into BL and compares it with 0x1a: an id of 26 or more
answers 0. Below 26 it zero-extends the id into ESI, loads the handler pointer
at `0x70ed00 + 4 * id` (mcp-connect.md:118 documents this table; its caller
mcp_poll_dispatch at 0x449ba9 passes a stack buffer and the low word of a
count), calls it when non-zero and answers with what came back — so EAX is the
handler's answer or 0. It restores EBX and ESI and ends with a bare `RET`.
Its only caller is mcp_poll_dispatch (XrefsTo 2026-12-17: 0x449ba9 in
FUN_00449b70), which ignores the answer. Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x44b190 0x44b1c0 /tmp/d.txt

# gaps-runs: 0044b190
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
    "null_edx_test_dropped",
    "id_bound_dropped",
    "id_read_from_second_byte",
    "handler_answer_not_propagated",
    "null_entry_answers_nonzero",
    "ebx_restore_dropped",
    "esi_restore_dropped",
)

FUNC = 0x44B190
NAME = "id_table_handler_dispatch"
TABLE = 0x70ED00                                # the handler table, 26 entries
ID_BOUND = 0x1A                                 # ids below this reach the table
BLOCK_SIZE = 32                                 # the buffer plus slack
NULL_ANSWER = 0x5A5A5A5A                        # what a null entry would fake
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 23 + 5) & 0xFF) for i in range(size))


SENTINEL = pattern(4)


def entry_stack():
    """The ESP machine.call leaves FUN_0044b190 at (the return word below it)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class World:
    """The rig: each non-null handler hooked, answering with the case's value."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.case = None
        self.table = [machine.r32(TABLE + 4 * index) for index in range(256)]  # slots past the bound are only read by mutants
        self.entries = self.table[:ID_BOUND]
        self.id_of_entry = {}                   # a handler address back to its id
        for index, entry in enumerate(self.entries):
            if entry:
                self.id_of_entry[entry] = index
                machine.hook(entry, self.make_handler(index), 0)   # the handlers bare-ret

    def reset(self, case):
        self.calls = []
        self.case = case
        case.arm(self.machine)

    def make_handler(self, id_index):
        def on_handler(machine):
            self.calls.append((id_index,
                               machine.mu.reg_read(UC_X86_REG_ECX),
                               machine.mu.reg_read(UC_X86_REG_EDX)))
            return self.case.answer
        return on_handler


def simulate(case, claim=None):
    """The model: which handler runs and what EAX ends at."""
    gated = case.edx != 0
    if not gated and claim != "null_edx_test_dropped":
        return [], 0
    id_byte = case.raw_block[1] if claim == "id_read_from_second_byte" else case.id_byte
    in_bound = id_byte < ID_BOUND
    if not in_bound and claim != "id_bound_dropped":
        return [], 0
    entry = case.world.table[id_byte]
    calls = [] if not entry else [(id_byte, case.buffer, case.edx)]
    if entry:
        answer = 0 if claim == "handler_answer_not_propagated" else case.answer
    elif claim == "null_entry_answers_nonzero":
        answer = NULL_ANSWER          # a null entry would fake an answer instead of none
    else:
        answer = 0
    return calls, answer


def verify(machine, world, case, claim=None):
    """One real call against the model."""
    world.reset(case)
    case.world = world
    want_calls, want_answer = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, ecx=case.buffer, edx=case.edx, limit=CALL_LIMIT,
                          regs={"EBX": case.entry_ebx, "ESI": case.entry_esi, "EDI": case.entry_edi})
    mu = machine.mu
    want_tuple = [(id_index, case.buffer, case.edx) for id_index, _b, _e in want_calls]
    if world.calls != want_tuple:
        diffs.append(f"the handlers saw {show(world.calls)}, the model wants {show(want_tuple)}")
    if answer != want_answer & 0xFFFFFFFF:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    got_ebx = mu.reg_read(UC_X86_REG_EBX)
    want_ebx = case.entry_ebx if claim != "ebx_restore_dropped" else \
        (case.entry_ebx & 0xFFFFFF00) | (case.id_byte & 0xFF)
    if got_ebx != want_ebx & 0xFFFFFFFF:
        diffs.append(f"EBX left at {got_ebx:#x}, the model wants {want_ebx & 0xFFFFFFFF:#x} "
                     f"(a dropped POP would leave the id byte in it)")
    got_esi = mu.reg_read(UC_X86_REG_ESI)
    want_esi = case.entry_esi if claim != "esi_restore_dropped" else world.table[case.id_byte]
    if got_esi != want_esi & 0xFFFFFFFF:
        diffs.append(f"ESI left at {got_esi:#x}, the model wants {want_esi & 0xFFFFFFFF:#x} "
                     f"(a dropped POP would leave the table entry in it)")
    for name, register, want in (("EDI", UC_X86_REG_EDI, case.entry_edi),):
        got = mu.reg_read(register)
        if got != want & 0xFFFFFFFF:
            diffs.append(f"{name} left at {got:#x}, the model wants {want & 0xFFFFFFFF:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    if left != entry_stack():
        diffs.append(f"ESP left at {left:#x}, the model wants {entry_stack():#x} (a bare ret)")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    got_block = machine.read(case.buffer, BLOCK_SIZE)
    if got_block != case.raw_block:
        for index in range(BLOCK_SIZE):
            if got_block[index] != case.raw_block[index]:
                diffs.append(f"the buffer changed at +{index:#x}: it holds "
                             f"{got_block[index]:#02x}, the model wants {case.raw_block[index]:#02x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def show(calls):
    return "[" + ", ".join("(" + ", ".join(str(v) for v in call) + ")" for call in calls) + "]"


class Case:
    """One call: the buffer bytes, the count and the answers."""

    def __init__(self, machine, id_byte, edx, answer=1):
        self.id_byte = id_byte & 0xFF
        self.edx = edx & 0xFFFFFFFF
        self.answer = answer
        self.buffer = machine.alloc(BLOCK_SIZE + 16)
        self.entry_ebx = 0x20048000             # incoming values the saves must give back
        self.entry_esi = 0x30001000
        self.entry_edi = 0x30002000
        self.raw_block = bytearray(pattern(BLOCK_SIZE))

    def arm(self, machine):
        """Seed the buffer; byte 0 is the id and the rest is sentinel."""
        self.raw_block[0] = self.id_byte
        machine.mu.mem_write(self.buffer, bytes(self.raw_block))


def fixed_cases(machine, world):
    """The cases that pin each part of the reading."""
    rng = random.Random(20261217)
    entries = [machine.r32(TABLE + 4 * index) for index in range(ID_BOUND)]
    null_id = next(i for i, entry in enumerate(entries) if not entry)          # an id with no handler
    over_bound = next(26 + i for i in range(64)                                 # an id whose slot past
                      if machine.r32(TABLE + 4 * (26 + i)))                     # the bound holds a pointer
    return [
        Case(machine, id_byte=5, edx=0x100, answer=rng.randrange(1, 1 << 30)),        # the gated path
        Case(machine, id_byte=null_id, edx=0x200, answer=rng.randrange(1, 1 << 30)),  # no handler at that id
        Case(machine, id_byte=over_bound, edx=0x300, answer=rng.randrange(1, 1 << 30)),  # the bound stops it
        Case(machine, id_byte=9, edx=0, answer=rng.randrange(1, 1 << 30)),            # null count: nothing runs
        Case(machine, id_byte=7, edx=0x400, answer=rng.randrange(1, 1 << 30)),        # another gated shape
    ]


def random_cases(rng, machine, count):
    """Ids, counts and answers of other shapes."""
    cases = []
    for _ in range(count):
        if rng.randrange(5):                                   # an id under the bound most of the time
            id_byte = rng.randrange(ID_BOUND)
        else:
            id_byte = rng.randrange(ID_BOUND, 256)
        count_word = rng.randrange(1, 0x10000) if rng.randrange(9) else 0
        cases.append(Case(machine, id_byte=id_byte, edx=count_word,
                          answer=rng.randrange(1, 1 << 30)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return f"id {case.id_byte:#x}, count {case.edx:#x}"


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
    cases = fixed_cases(machine, world)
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