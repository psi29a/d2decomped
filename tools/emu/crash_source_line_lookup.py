# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004020D0 (crash_source_line_lookup), a DbgHelp source line.

    cd tools/emu && .venv/bin/python crash_source_line_lookup.py --exe <game.exe> --mutation-check

# gaps-runs: 004020d0

One stack word the address, ESI the out line and EDI a 0x100-byte out file
(crash-report.md "Stacks, symbols and modules"). Both outs are zeroed, then
under the critical section at 0x98a6f0: the DbgHelp DLL loads when 0x98a680
is clear (FUN_00401b00) and SymInitialize runs when 0x98a6b0 is clear
(FUN_00401cb0), either failure leaving. The entry at 0x98a6e8 is called with
the process handle from 0x74c6f0, the address, a zero word and two frame
locals — a struct whose first word is 0x18 — and on a true answer the string
behind the struct (its +0xc) goes to EDI through strncpy_s with bound 0x100
and count -1, while the dword at its +8 becomes the out line. The function
answers whether that happened; every other way out answers false. Checked
against game.exe only; d2d's crash reports are Sentry's.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "load_failure_continues",
    "init_failure_continues",
    "entry_null_still_called",
    "handle_wrong_source",
    "displacement_arg_not_zero",
    "struct_size_wrong",
    "file_offset_wrong",
    "line_field_wrong",
    "copy_size_wrong",
    "success_returns_zero",
    "enter_target_wrong",
    "leading_outs_skipped",
)

FUNC = 0x4020D0                 # stack the address; ESI out line, EDI out file; ret 4
NAME = "crash_source_line_lookup"
ENTER_CS_IAT = 0x6CC218         # call [0x6cc218]: EnterCriticalSection's stub slot
LEAVE_CS_IAT = 0x6CC214         # call [0x6cc214]: LeaveCriticalSection's stub slot
LOAD_DBGHELP = 0x401B00         # loads DbgHelp.dll once; bool answer, plain RET
SYMINIT = 0x401CB0              # runs SymInitialize once; bool answer, plain RET
STRNCPY = 0x6859D2              # (dest, size, src, count), caller cleans, plain RET
LOADED_AT = 0x98A680            # the DLL-loaded flag
INITIALIZED_AT = 0x98A6B0       # the SymInitialize byte
ENTRY_AT = 0x98A6E8             # the line entry's function pointer
SECTION_AT = 0x98A6F0           # the critical section handed to enter/leave
HANDLE_AT = 0x74C6F0            # the process handle word
STRUCT_SIZE = 0x18              # the struct's first word
FILE_CAPACITY = 0x100
LINE_MARK = 0x3C3C3C3C          # what the line out holds before the call
FILE_FILL = 0x5A                # what the file out holds before the call


def base():
    """The stack top machine.call starts at; the function's ret 4 restores it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Case:
    """One run: the three global gates and the answers each helper gives."""

    def __init__(self, loaded=True, load_answer=1, init_byte_set=True, init_answer=1,
                 entry_present=True, lookup_answer=1, handle=0x00000BAC, address=0x404A60,
                 line_out=0x2A, line_other=0x11223344, disp_out=0x77):
        self.address = address & 0xFFFFFFFF
        self.loaded = loaded
        self.load_answer = load_answer & 0xFF
        self.init_byte_set = init_byte_set
        self.init_answer = init_answer & 0xFF
        self.entry_present = entry_present
        self.lookup_answer = lookup_answer & 0xFFFFFFFF
        self.handle = handle & 0xFFFFFFFF
        self.line_out = line_out & 0xFFFFFFFF
        self.line_other = line_other & 0xFFFFFFFF
        self.disp_out = disp_out & 0xFFFFFFFF

    def plant(self, machine):
        """The globals and the two out buffers."""
        machine.w32(LOADED_AT, 1 if self.loaded else 0)
        machine.mu.mem_write(INITIALIZED_AT, bytes([1 if self.init_byte_set else 0]))
        machine.w32(HANDLE_AT, self.handle)
        self.line_ptr = machine.alloc(8)
        machine.mu.mem_write(self.line_ptr, LINE_MARK.to_bytes(4, "little"))
        self.file_ptr = machine.alloc(0x110)
        machine.mu.mem_write(self.file_ptr, bytes([FILE_FILL]) * 0x110)
        self.name_buf = machine.alloc(24)             # the struct's +0xc names this
        machine.mu.mem_write(self.name_buf, b"SourceFile.c\0")


class Rig:
    """Every gate and helper recorded; the entry pointer aims at our stub."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = Case()
        self.entry_stub = None
        machine.slots[machine.r32(ENTER_CS_IAT)] = ("EnterCriticalSection", self.on_enter)
        machine.slots[machine.r32(LEAVE_CS_IAT)] = ("LeaveCriticalSection", self.on_leave)
        self.entry_stub = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[self.entry_stub] = ("SymGetLineEntry", self.on_entry)
        machine.hook(LOAD_DBGHELP, self.on_load, 0)
        machine.hook(SYMINIT, self.on_init, 0)
        machine.hook(STRNCPY, self.on_strncpy, 0)

    def arm(self, case):
        self.case = case
        self.machine.w32(ENTRY_AT, self.entry_stub if case.entry_present else 0)

    def on_enter(self, machine):
        self.events.append(("enter", machine.arg(0)))
        return (0, 1)

    def on_leave(self, machine):
        self.events.append(("leave",))
        return (0, 1)

    def on_load(self, machine):
        self.events.append(("load_dbghelp",))
        return self.case.load_answer

    def on_init(self, machine):
        self.events.append(("sym_init",))
        return self.case.init_answer

    def on_entry(self, machine):
        ebp = machine.mu.reg_read(UC_X86_REG_EBP)
        struct = machine.arg(4)
        size_word = machine.r32(struct)
        self.events.append(("entry", machine.arg(0), machine.arg(1), machine.arg(2),
                            (machine.arg(3) - ebp) & 0xFFFFFFFF,
                            (struct - ebp) & 0xFFFFFFFF, size_word))
        if self.case.lookup_answer:
            machine.w32(struct + 8, self.case.line_out)
            machine.w32(struct + 4, self.case.line_other)
            machine.w32(struct + 0xC, self.case.name_buf)   # the struct's file name pointer
            machine.w32(machine.arg(3), self.case.disp_out)
        return (self.case.lookup_answer, 5)

    def on_strncpy(self, machine):
        self.events.append(("strncpy", machine.arg(0), machine.arg(1),
                            machine.arg(2), machine.arg(3)))
        return 0


def plan(case, mutation=None):
    """The events game.exe's own code produces; one expectation bends per claim."""
    events = []
    if mutation == "enter_target_wrong":
        events.append(("enter", SECTION_AT + 0x10))
    else:
        events.append(("enter", SECTION_AT))

    load_needed = not case.loaded
    init_needed = not case.init_byte_set
    lookup_ok = case.lookup_answer != 0
    failed = False
    if load_needed:
        events.append(("load_dbghelp",))
        failed = case.load_answer == 0 and mutation != "load_failure_continues"
    if not failed:
        if init_needed:
            events.append(("sym_init",))
            failed = case.init_answer == 0 and mutation != "init_failure_continues"
    if not failed and (case.entry_present or mutation == "entry_null_still_called"):
        handle = 0x00000BAD if mutation == "handle_wrong_source" else case.handle
        zero_word = 1 if mutation == "displacement_arg_not_zero" else 0
        events.append(("entry", handle, case.address, zero_word, -0x14 & 0xFFFFFFFF,
                       -0x2C & 0xFFFFFFFF,
                       0x40 if mutation == "struct_size_wrong" else STRUCT_SIZE))
        if lookup_ok or mutation == "entry_null_still_called":
            src = case.line_out if mutation == "file_offset_wrong" else case.name_buf
            copy_size = 0xFF if mutation == "copy_size_wrong" else FILE_CAPACITY
            events.append(("strncpy", case.file_ptr, copy_size, src & 0xFFFFFFFF,
                           -1 & 0xFFFFFFFF))

    events.append(("leave",))
    return events


def want_ok(case, reached_lookup, mutation=None):
    ok = 1 if (reached_lookup and case.lookup_answer != 0) else 0
    if mutation == "success_returns_zero":
        ok = 1 - ok
    return ok


def show(events):
    def word(value):
        if isinstance(value, str):
            return value
        return f"{value & 0xFFFFFFFF:#x}"
    return "[" + ", ".join("(" + ", ".join([event[0]] + [word(v) for v in event[1:]]) + ")"
                           for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    rig.arm(case)
    case.plant(machine)
    want_events = plan(case, claim)
    result = machine.call(FUNC, case.address, ecx=0, edx=0,
                          regs={"esi": case.line_ptr, "edi": case.file_ptr}, limit=200000)
    mu = machine.mu
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want_events)}")

    lookup_reached = any(event[0] == "entry" for event in rig.events)
    success = lookup_reached and case.lookup_answer != 0
    if claim == "leading_outs_skipped":
        want_line, want_first = LINE_MARK, FILE_FILL
    else:
        want_line = (case.line_other if claim == "line_field_wrong" else case.line_out) \
            if success else 0
        want_first = 0
    seen_line = machine.r32(case.line_ptr)
    if seen_line != want_line:
        diffs.append(f"[esi] holds {seen_line:#x}, the model wants {want_line:#x}")
    first_byte = mu.mem_read(case.file_ptr, 1)[0]
    if first_byte != want_first:
        diffs.append(f"[edi] holds {first_byte:#x}, the model wants {want_first:#x}")

    ok = want_ok(case, lookup_reached, claim)
    if (result & 0xFF) != ok:
        diffs.append(f"the answer was {result & 0xFF:#x}, the model wants {ok:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != base():
        diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(),                                             # loaded and initialized: success
        Case(loaded=False, load_answer=0),                  # the DLL fails to load
        Case(loaded=True, init_byte_set=False, init_answer=0),  # SymInitialize fails
        Case(entry_present=False),                          # no entry: false, outs untouched
        Case(lookup_answer=0),                              # the entry answers false
        Case(loaded=False, init_byte_set=False),            # both gates run, then success
    ]


def random_cases(rng, count):
    """Gate settings and answers of their own."""
    cases = []
    for _ in range(count):
        cases.append(Case(
            loaded=rng.random() < 0.5, load_answer=rng.choice([0, 1]),
            init_byte_set=rng.random() < 0.5, init_answer=rng.choice([0, 1]),
            entry_present=rng.random() < 0.9, lookup_answer=rng.choice([0, 1, 2]),
            handle=rng.getrandbits(32), address=0x400000 + rng.getrandbits(24),
            line_out=rng.getrandbits(32), disp_out=rng.getrandbits(32)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"loaded {case.loaded}/{case.load_answer:#x}, init "
            f"{case.init_byte_set}/{case.init_answer:#x}, entry {case.entry_present}, "
            f"lookup {case.lookup_answer:#x}")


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