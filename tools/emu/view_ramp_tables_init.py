#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00475df0: the five view ramp tables are built once, behind five guards.

    cd tools/emu && .venv/bin/python view_ramp_tables_init.py --mutation-check

The reading (Ghidra `Disasm 0x475df0 0x475eb0`, 2026-12-15) is: five image
dwords at 0x7b953c, 0x7b9540, 0x7b9544, 0x7b954c and 0x7b9550 each carry a
guard; the first one that is not 0 takes the internal-error path (0x408090 with
the line 0xca..0xce, then 0x408a60 on ".\\SRC\\?" and 0x681e09 with -1, which
does not return). With the five at 0 the function copies 0x3100 bytes over
0x7b5c10 (0x4fb1c0, ECX the target), then builds the tables in order:
0x475c40(0x20, 8), 0x475b80(0x20, 0x10), 0x475b80(0x20, 0x20),
0x475d30(0x20, 0x20) and 0x475b80(0x20, 0x28), storing each pointer in the
matching slot. The word at 0x7b9548, between the third and the fourth slot, is
left alone. Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x475df0 0x475eb0 /tmp/d.txt

# gaps-runs: 00475df0
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EBX,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "first_guard_dropped",
    "guard_order_swapped",
    "guard_line_wrong",
    "report_file_wrong",
    "report_caller_wrong",
    "exit_code_wrong",
    "copy_dropped",
    "copy_target_wrong",
    "builder_order_swapped",
    "dwords_dropped",
    "dwords_rows_wrong",
    "dwords_columns_wrong",
    "dwords_slot_wrong",
    "bytes_first_columns_wrong",
    "bytes_second_columns_wrong",
    "bytes_third_columns_wrong",
    "grid_dropped",
    "grid_rows_wrong",
    "grid_slot_wrong",
    "store_dropped",
    "untouched_clobbered",
    "return_value_dropped",
    "ret_word_wrong",
)

FUNC = 0x475DF0
NAME = "view_ramp_tables_init"
SLOTS = (0x7B953C, 0x7B9540, 0x7B9544, 0x7B954C, 0x7B9550)   # the five table pointers
GAP = 0x7B9548                                              # the word between the third and the fourth
BELOW = (0x7B9534, 0x7B9538)                                # view state words below the slots
ABOVE = (0x7B9554, 0x7B9558)                                # the cached handles above the slots
TABLE = 0x7B5C10                                            # the 0x3100-byte table the copy fills
FIXED_COPY = 0x4FB1C0                                       # FUN_004fb1c0, memcpy of 0x3100 bytes
RAMB_DWORDS = 0x475C40                                      # FUN_00475c40, view_ramp_dwords
RAMB_BYTES = 0x475B80                                       # FUN_00475b80, view_ramp_bytes
GRID_BUILD = 0x475D30                                       # FUN_00475d30, block_ptr_grid_build
ASSERT_CALLER = 0x408090                                    # returns its caller address
REPORT = 0x408A60                                           # the internal-error report
EXIT = 0x681E09                                             # the process exit
LINES = (0xCA, 0xCB, 0xCC, 0xCD, 0xCE)
OTHER_LINE = 0xCF
FILE = 0x6CC837
OTHER_FILE = 0x6DD070
CASE_RETURN = 0x475E03                                      # the address after the shared call
OTHER_CASE_RETURN = 0x475E04
EXIT_CODE = 0xFFFFFFFF
ROWS = 0x20
DWORD_COLUMNS = 8
BYTES_COLUMNS = (0x10, 0x20, 0x28)
GRID_COLUMNS = 0x20
OTHER_ROWS = 0x1F
WORD_MASK = 0xFFFFFFFF
ENTRY_BYTES = 4                                             # the return word, no argument
CALL_LIMIT = 200000


class Halt(Exception):
    """game.exe took the internal-error path."""


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 17 + 3) & 0xFF) for i in range(size))


class Case:
    """One run: the five guard words, the neighbours and the five answer blocks."""

    def __init__(self, machine, values=(0, 0, 0, 0, 0), gap=0, neighbours=(0, 0, 0, 0)):
        self.values = list(values)
        self.gap = gap
        self.below = list(neighbours[:2])
        self.above = list(neighbours[2:])
        self.pointers = [machine.alloc(8) for _ in range(len(SLOTS))]

    def arm(self, machine):
        """Seed the image words the function reads and writes."""
        for slot, value in zip(SLOTS, self.values, strict=True):
            machine.w32(slot, value)
        machine.w32(GAP, self.gap)
        for address, value in zip(BELOW, self.below, strict=True):
            machine.w32(address, value)
        for address, value in zip(ABOVE, self.above, strict=True):
            machine.w32(address, value)


def builders():
    """The five build calls in order: the kind, the callee, the rows, the columns, the slot."""
    return [
        ("dwords", RAMB_DWORDS, ROWS, DWORD_COLUMNS, 0),
        ("bytes", RAMB_BYTES, ROWS, BYTES_COLUMNS[0], 1),
        ("bytes", RAMB_BYTES, ROWS, BYTES_COLUMNS[1], 2),
        ("grid", GRID_BUILD, ROWS, GRID_COLUMNS, 3),
        ("bytes", RAMB_BYTES, ROWS, BYTES_COLUMNS[2], 4),
    ]


def simulate(case, claim=None):
    """The calls one run makes and the words it leaves."""
    events = []
    order = list(range(len(SLOTS)))
    if claim == "guard_order_swapped":
        order.reverse()
    for index in order:
        value = case.values[index]
        if index == 0 and claim == "first_guard_dropped":
            value = 0
        if value:
            line = OTHER_LINE if claim == "guard_line_wrong" else LINES[index]
            events.append(("assert", line))
            file_string = OTHER_FILE if claim == "report_file_wrong" else FILE
            caller = OTHER_CASE_RETURN if claim == "report_caller_wrong" else CASE_RETURN
            events.append(("report", file_string, caller))
            events.append(("exit", 0 if claim == "exit_code_wrong" else EXIT_CODE))
            return events, None, None, None
    plan = builders()[::-1] if claim == "builder_order_swapped" else builders()
    if claim != "copy_dropped":
        events.append(("copy", 0x7B5C00 if claim == "copy_target_wrong" else TABLE))
    kept = list(case.values)
    for position, (kind, _callee, rows, columns, slot) in enumerate(plan):
        if kind == "dwords":
            if claim == "dwords_dropped":
                continue
            rows = OTHER_ROWS if claim == "dwords_rows_wrong" else rows
            columns = 0x10 if claim == "dwords_columns_wrong" else columns
            slot = 1 if claim == "dwords_slot_wrong" else slot
        elif kind == "grid":
            if claim == "grid_dropped":
                continue
            rows = OTHER_ROWS if claim == "grid_rows_wrong" else rows
            slot = 2 if claim == "grid_slot_wrong" else slot
        elif claim == "bytes_first_columns_wrong" and slot == 1:
            columns = 0x20
        elif claim == "bytes_second_columns_wrong" and slot == 2:
            columns = 0x10
        elif claim == "bytes_third_columns_wrong" and slot == 4:
            columns = 0x20
        events.append((kind, rows, columns))
        if claim != "store_dropped":
            kept[slot] = case.pointers[position]
    untouched = [case.gap] * 4 if claim == "untouched_clobbered" else case.below + case.above
    answer = 0 if claim == "return_value_dropped" else case.pointers[-1]
    return events, kept, untouched, answer


def entry_stack():
    """The ESP machine.call starts FUN_00475df0 at."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES


class World:
    """The rig: the five builders, the fixed copy and the internal-error trio hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        self.index = 0
        machine.hook(FIXED_COPY, self.on_copy, 0)
        for kind, callee in (("dwords", RAMB_DWORDS), ("bytes", RAMB_BYTES), ("grid", GRID_BUILD)):
            machine.hook(callee, lambda frame, kind=kind: self.on_build(frame, kind), 2)
        machine.hook(ASSERT_CALLER, self.on_assert, 1)
        machine.hook(REPORT, self.on_report, 2)
        machine.hook(EXIT, self.on_exit, 1)

    def reset(self, case):
        self.events = []
        self.case = case
        self.index = 0
        case.arm(self.machine)

    def on_copy(self, machine):
        self.events.append(("copy", machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_build(self, machine, kind):
        self.events.append((kind, machine.arg(0), machine.arg(1)))
        pointer = self.case.pointers[self.index]
        self.index += 1
        return pointer

    def on_assert(self, machine):
        ret = machine.r32(machine.mu.reg_read(UC_X86_REG_ESP))
        self.events.append(("assert", machine.arg(0)))
        return ret

    def on_report(self, machine):
        self.events.append(("report", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        self.events.append(("exit", machine.arg(0) & WORD_MASK))
        raise Halt()


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & WORD_MASK:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_slots, want_untouched, want_answer = simulate(case, claim)
    diffs = []
    try:
        machine.call(FUNC, limit=CALL_LIMIT)
        stopped = "ret"
    except Halt:
        stopped = "halt"
    except CaseFailure:
        raise
    mu = machine.mu
    if stopped != ("halt" if want_slots is None else "ret"):
        diffs.append(f"the run stopped {stopped}, the model wants "
                     f"{'halt' if want_slots is None else 'ret'}")
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if want_slots is not None:
        for index, slot in enumerate(SLOTS):
            left = machine.r32(slot)
            if left != want_slots[index] & WORD_MASK:
                diffs.append(f"the slot {slot:#x} left at {left:#x}, the model wants "
                             f"{want_slots[index] & WORD_MASK:#x}")
        for address, want in zip(BELOW + ABOVE, want_untouched, strict=True):
            left = machine.r32(address)
            if left != want & WORD_MASK:
                diffs.append(f"the word {address:#x} left at {left:#x}, the model wants {want & WORD_MASK:#x}")
    left = machine.r32(GAP)
    if left != case.gap & WORD_MASK:
        diffs.append(f"the gap word left at {left:#x}, the model wants {case.gap & WORD_MASK:#x}")
    if stopped == "ret":
        left = mu.reg_read(UC_X86_REG_ESP)
        want_esp = entry_stack() + (8 if claim == "ret_word_wrong" else ENTRY_BYTES)
        if left != want_esp:
            diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
        for name, register, want in (("EAX", UC_X86_REG_EAX, want_answer),
                                     ("EBP", UC_X86_REG_EBP, 0), ("EBX", UC_X86_REG_EBX, 0),
                                     ("ECX", UC_X86_REG_ECX, TABLE), ("EDX", UC_X86_REG_EDX, 0),
                                     ("EDI", UC_X86_REG_EDI, 0), ("ESI", UC_X86_REG_ESI, 0)):
            got = mu.reg_read(register)
            if got != want & WORD_MASK:
                diffs.append(f"{name} left at {got:#x}, the model wants {want & WORD_MASK:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC and stopped == "ret":
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                   # the five at 0, the tables are built
        Case(machine, values=(1, 0, 0, 0, 0)),                           # the first guard is taken
        Case(machine, values=(0, 1, 0, 0, 0)),                           # the second guard
        Case(machine, values=(0, 0, 1, 0, 0)),                           # the third guard
        Case(machine, values=(0, 0, 0, 1, 0)),                           # the fourth guard
        Case(machine, values=(0, 0, 0, 0, 1)),                           # the fifth guard
        Case(machine, values=(1, 0, 1, 0, 0)),                           # two guards, the first in address order
        Case(machine, values=(0, 0, 0, 1, 1)),                           # the last two guards
        Case(machine, values=(2, 3, 4, 5, 6)),                           # five guards, the first wins
        Case(machine, gap=0x77, neighbours=(0x11, 0x22, 0x33, 0x44)),    # the words around the slots
    ]


def random_cases(rng, machine, count):
    """Runs with other guard words and other words around the slots."""
    cases = []
    for _ in range(count):
        values = tuple(0 if rng.randrange(4) else rng.randrange(1, 0x10000) for _ in SLOTS)
        cases.append(Case(machine,
                          values=values,
                          gap=rng.randrange(0x10000),
                          neighbours=tuple(rng.randrange(0x10000) for _ in range(4))))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"guards {[hex(v) for v in case.values]}, gap {case.gap:#x}, "
            f"neighbours {[hex(v) for v in case.below + case.above]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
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
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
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