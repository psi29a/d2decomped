#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00430A20: free the realm list DAT_00779988 and clear its pointer.

# gaps-runs: 00430a20

    cd tools/emu && .venv/bin/python realm_list_free.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x430a20 0x430af2`, 2026-12-24; the doc is
frontend-mainmenus.md "The realm list") is: a void(void), plain RET, returning
1. A null `DAT_00779988` skips everything and returns at once — not even ESI
is pushed. Otherwise, while the signed count at `DAT_0077998c` is above zero,
every entry pointer in the array: a null one is skipped; its description
(+4) is freed through the debug free `FUN_0040b3c0(ptr, .\\Src\\MainMenus.cpp
at 0x6d41c0, 0x113a, 0)` — fatal at line 0x1139 when null; its name (+0) is
freed with line 0x113c — fatal at line 0x113b (0x430aeb tail-jumps into the
same assert pair) when null; then the entry itself with line 0x113e. The array
is freed with line 0x1141, `DAT_00779988` is zeroed and the count is left
alone. ESI is pushed only on that path and restored before the RET. Its
callers are realm_list_load (0x434060), a jump at LAB_00437a60 and the end of
FUN_00437b90 (frontend-mainmenus.md:132). Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x430a20 0x430af2 /tmp/d.txt

Every callee is a recorded stand-in (the debug free and the assert trio), so
the events are the claim; the planted entries make each free's pointer, line
number and the two globals observable. The real allocator behind 0x40b3c0
would touch heap metadata this machine has none of.

Checks game.exe only: no d2d counterpart can be claimed yet —
frontend-mainmenus.md lists the realm list as Battle.net-side with
"no counterpart".
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "desc_line_wrong",
    "name_free_missing",
    "entry_free_missing",
    "array_free_missing",
    "null_entry_freed",
    "negative_count_looped",
    "name_null_not_fatal",
    "name_fatal_line_wrong",
    "desc_null_line_wrong",
    "list_pointer_kept",
    "count_cleared_wrong",
    "ret_zero",
    "esi_clobbered",
)

FUNC = 0x430A20
NAME = "realm_list_free"
LIST_POINTER = 0x779988           # DAT_00779988: the entry array, or null
COUNT_WORD = 0x77998C             # DAT_0077998c: the signed entry count
DEBUG_FREE = 0x40B3C0             # free(ptr, file tag in EDX, line, 0), RET 8
ASSERT_CALLER = 0x408090          # returns its answer; the pushes are cleaned by ADD ESP
ERROR_REPORT = 0x408A60           # takes the file pointer and the assert's answer
EXIT_PROCESS = 0x681E09           # ends emulation for real via Fatal below
DESC_LINE = 0x113A                # freeing an entry's description (+4)
DESC_FATAL = 0x1139               # a null description
NAME_LINE = 0x113C                # freeing an entry's name (+0)
NAME_FATAL = 0x113B               # a null name (0x430aeb joins the same pair)
ENTRY_LINE = 0x113E               # freeing the entry itself
ARRAY_LINE = 0x1141               # freeing the array, then the pointer clears
ERROR_FILE = 0x6CC837             # the empty string the report reads
ASSERT_ANSWER = 0x1A1A1A1A        # what the assert hook hands back to the report
FILE_TAG = 0x6D41C0               # .\Src\MainMenus.cpp (frontend-mainmenus.md:11)

ENTRY_SIZE = 8                    # +0 the name pointer, +4 the description pointer
SENTINEL = {"esi": 0xE51E51E5}


class Fatal(Exception):
    """Raised when the exit hook fires, so a case can assert it happened."""

    def __init__(self, value):
        super().__init__(f"exit({value:#x})")
        self.value = value


class CaseFailure(Exception):
    pass


def label_for(address, names):
    """The planted buffers become names; anything else stays an address."""
    if address in names:
        return names[address]
    return f"{address & 0xFFFFFFFF:#x}"


class Rig:
    """The debug free and the assert trio recorded; the globals are real memory."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.names = {}            # address -> label of the planted buffers
        machine.hook(DEBUG_FREE, self.on_free, 2)
        machine.hook(ASSERT_CALLER, self.on_assert, 0)
        machine.hook(ERROR_REPORT, self.on_error, 0)
        machine.hook(EXIT_PROCESS, self.on_exit, 0)

    def on_free(self, machine):
        ptr = machine.mu.reg_read(emu.UC_X86_REG_ECX)
        tag = machine.mu.reg_read(emu.UC_X86_REG_EDX)
        self.events.append(("free", label_for(ptr, self.names), machine.arg(0),
                            machine.arg(1), tag == FILE_TAG))
        return 0

    def on_assert(self, machine):
        self.events.append(("assert", machine.arg(0)))
        return ASSERT_ANSWER

    def on_error(self, machine):
        self.events.append(("error", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        value = machine.arg(0)
        if value >= 0x80000000:
            value -= 1 << 32                       # the only code seen: -1
        self.events.append(("exit", value))
        raise Fatal(value)


class Case:
    """One run: the global words as they arrive and the entries behind them."""

    def __init__(self, count=2, desc_nulls=(), name_nulls=(),
                 null_entries=(), list_null=False):
        self.count = count
        self.desc_nulls = frozenset(desc_nulls)
        self.name_nulls = frozenset(name_nulls)
        self.null_entries = frozenset(null_entries)
        self.list_null = list_null
        self.arrival_list = 0

    @property
    def slots(self):
        """The array covers everything planted, at least the four fixed cases use."""
        return max(self.count, 4)

    def arm(self, machine, rig):
        """Plant the array, its entries and the two globals; return each index's parts.

        Every index below `slots` gets a dict of its entry, description and name
        pointers (0 when planted null), so the model can label them too.
        """
        machine.w32(COUNT_WORD, self.count & 0xFFFFFFFF)
        if self.list_null:
            machine.w32(LIST_POINTER, 0)
            self.arrival_list = 0
            return {}
        parts = {}
        for index in range(self.slots):
            part = {"entry": 0, "desc": 0, "name": 0}
            if index not in self.null_entries:
                entry = machine.alloc(ENTRY_SIZE)
                part["entry"] = entry
                rig.names[entry] = f"entry{index}"
                if index not in self.desc_nulls:
                    part["desc"] = machine.alloc(4)
                    rig.names[part["desc"]] = f"desc{index}"
                if index not in self.name_nulls:
                    part["name"] = machine.alloc(4)
                    rig.names[part["name"]] = f"name{index}"
            parts[index] = part
        array = machine.alloc(4 * self.slots)
        for index, part in parts.items():
            machine.w32(array + 4 * index, part["entry"] & 0xFFFFFFFF)
            if part["entry"]:
                machine.w32(part["entry"], part["name"])
                machine.w32(part["entry"] + 4, part["desc"])
        rig.names[array] = "array"
        machine.w32(LIST_POINTER, array)
        self.arrival_list = array
        return parts


def entry_stack():
    """The ESP machine.call starts FUN_00430A20 at: no argument, no frame."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def plan(case, parts, names, mutation=None):
    """The events, the two globals, EAX and ESP a real run must produce.

    One expectation bends per claim; every bend is observable on some fixed case.
    """
    count = case.count & 0xFFFFFFFF
    signed = case.count - (1 << 32) if case.count >= 0x80000000 else case.count
    esp = entry_stack() + 4                       # no frame; the pushes balance
    if case.list_null:                            # the null list returns before anything
        return [], case.arrival_list, count, 1, esp, False
    loop_over = range(max(0, signed))
    if mutation == "negative_count_looped":       # a negative count runs the planted walk
        loop_over = range(len(parts))

    def label(address):
        return label_for(address, names)

    events = []
    fatal_line = None
    for index in loop_over:
        part = parts.get(index, {"entry": 0, "desc": 0, "name": 0})
        if not part["entry"]:
            if mutation == "null_entry_freed":    # the model frees a null entry's description
                events.append(("free", label(0), DESC_LINE, 0, True))
            continue
        if index in case.desc_nulls:
            fatal_line = DESC_FATAL + (1 if mutation == "desc_null_line_wrong" else 0)
            break
        desc_line = DESC_LINE - 1 if mutation == "desc_line_wrong" else DESC_LINE
        events.append(("free", label(part["desc"]), desc_line, 0, True))
        if index in case.name_nulls:
            if mutation != "name_null_not_fatal":
                fatal_line = NAME_FATAL + (1 if mutation == "name_fatal_line_wrong" else 0)
                break
        elif mutation != "name_free_missing":
            events.append(("free", label(part["name"]), NAME_LINE, 0, True))
        if mutation != "entry_free_missing":
            events.append(("free", label(part["entry"]), ENTRY_LINE, 0, True))

    if fatal_line is not None:
        events += [("assert", fatal_line), ("error", ERROR_FILE, ASSERT_ANSWER), ("exit", -1)]
        return events, case.arrival_list, count, 0, esp, True
    if mutation != "array_free_missing":
        events.append(("free", "array", ARRAY_LINE, 0, True))
    list_after = case.arrival_list if mutation == "list_pointer_kept" else 0
    count_after = 0 if mutation == "count_cleared_wrong" else count
    eax = 0 if mutation == "ret_zero" else 1
    return events, list_after, count_after, eax, esp, False


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [str(v) if isinstance(v, (str, bool))
                           else f"{v & 0xFFFFFFFF:#x}" for v in event[1:]]) + ")"
                          for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    rig.names = {}
    parts = case.arm(machine, rig)
    want = plan(case, parts, rig.names, claim)
    try:
        machine.call(FUNC, regs=dict(SENTINEL), limit=200000)
        fatal = None
    except Fatal as err:
        fatal = err.value
    mu = machine.mu
    diffs = []
    if rig.events != want[0]:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want[0])}")
    list_now = machine.r32(LIST_POINTER)
    count_now = machine.r32(COUNT_WORD)
    if list_now != want[1] & 0xFFFFFFFF:
        diffs.append(f"DAT_00779988 left at {list_now:#x}, the model wants "
                     f"{want[1] & 0xFFFFFFFF:#x}")
    if count_now != want[2]:
        diffs.append(f"DAT_0077998c left at {count_now:#x}, the model wants {want[2]:#x}")
    if fatal is not None:
        if not want[5] or fatal != -1:
            diffs.append(f"the run ended exit({fatal:#x}), the model wants "
                         f"{'a non-fatal return' if not want[5] else 'a different one'}")
    else:
        if want[5]:
            diffs.append("the model expected a fatal run but the function returned")
        if mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            diffs.append(f"the run stopped at {mu.reg_read(emu.UC_X86_REG_EIP):#x}")
        if mu.reg_read(UC_X86_REG_EAX) != want[3] & 0xFFFFFFFF:
            diffs.append(f"EAX left at {mu.reg_read(UC_X86_REG_EAX):#x}, "
                         f"the model wants {want[3] & 0xFFFFFFFF:#x}")
        sp = mu.reg_read(UC_X86_REG_ESP)
        if sp != want[4]:
            diffs.append(f"ESP left at {sp:#x}, the model wants {want[4]:#x}")
        esi_expect = 0 if claim == "esi_clobbered" else SENTINEL["esi"]
        got = mu.reg_read(UC_X86_REG_ESI)
        if got != esi_expect:
            diffs.append(f"ESI left at {got:#x}, the model wants {esi_expect:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(count=2),                             # the plain walk and frees
        Case(count=5, list_null=True),             # a null list returns at once
        Case(count=1, desc_nulls=(0,)),            # fatal 0x1139 before any free
        Case(count=1, name_nulls=(0,)),            # the description frees, then 0x113b
        Case(count=0),                             # the count gate skips the loop
        Case(count=-3),                            # a negative count skips it too
        Case(count=2, null_entries=(1,)),          # the second entry of two is null
        Case(count=3, null_entries=(1,)),          # a null entry mid-walk is skipped
    ]


def random_cases(rng, count):
    """Counts, nulls and list pointers of their own."""
    cases = []
    for _ in range(count):
        if rng.randrange(8) == 0:
            cases.append(Case(count=rng.randrange(-3, 6), list_null=True))
            continue
        count_value = rng.choice([rng.randrange(-4, 5), 0, 1, 2])
        slots = max(count_value, 4)
        nulls = tuple(index for index in range(slots) if rng.randrange(5) == 0)
        cases.append(Case(
            count=count_value,
            desc_nulls=tuple(i for i in nulls if rng.randrange(2)),
            name_nulls=tuple(i for i in nulls if rng.randrange(2)),
            null_entries=nulls))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    state = "null list" if case.list_null else f"count {case.count}"
    return (f"{state}, desc-nulls {sorted(case.desc_nulls)}, name-nulls "
            f"{sorted(case.name_nulls)}, null entries {sorted(case.null_entries)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    rig = Rig(machine)
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()