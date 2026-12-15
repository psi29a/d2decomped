# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's type 9 control movie set, FUN_00506910.

Run: cd tools/emu; .venv/bin/python -u control_type9_movie_set.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 00506910

A setter for the control frontier-ring.md lists among the type 9 controls
(`control_type9_pair_store`, `control_type9_video_frame`,
`control_type9_run_callback`). ECX-free: three stack arguments, the control
record, the name and a kind word, with `RET 0xc`. The control's first dword
must be 9 or the internal error path runs at line 0x53.

Then `_strncpy` (FUN_00687330, chat.md) copies 0x100 bytes of the name into
the control at +0x40, `FUN_004f5e80` closes the video record at +0x140 and
`FUN_004f5e00` opens it again with that name, the record and the kind word —
the driver's open slot, which gdi-driver.md "Videos" reads as name, record
and kind. A second `_strncpy` puts 0x104 bytes of the same name into the
global buffer at 0x87e860, the one `control_type9_video_frame` reads back,
and the low byte of the kind word goes into the byte at 0x87e964, the dword
right after that buffer. The answer is 1.

Every callee is hooked and each records what it was handed, and the byte at
0x87e964 is read back after the run, so the kind guard, the two copies with
their lengths, the close, the open triple and the byte are part of what the
cases pin. Fixed cases cover the kind 9 with each of a Smacker kind, a still
kind and a word whose high byte differs, a control of kind 8, of kind 0 and
with another dword at +4; 20 more are random. `--mutation-check` plants
defects in the model and requires each to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EDI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x506910
ADDRESS_CALL = 0x408090                         # hands back its call site
ASSERT_MSG = 0x408A60                           # the internal error report
FATAL_EXIT = 0x681E09                           # exit, never returns
STRNCPY = 0x687330                              # _strncpy, the caller clears
CLOSE_SLOT = 0x4F5E80                           # renderer_video_closeslot
OPEN_SLOT = 0x4F5E00                            # renderer_video_openslot
ASSERT_TEXT = 0x6CC837                          # the report's text pointer
ASSERT_RESULT = 0xDEAD0057                      # what the hooked address call gives
LINE = 0x53                                     # the kind guard's line
KIND = 9                                        # the control kind this setter takes
NAME = 0x40                                     # the control's name field
VIDEO = 0x140                                   # the control's video record
COPY_CONTROL = 0x100                            # the length into the control
COPY_GLOBAL = 0x104                             # the length into the buffer
BUFFER = 0x87E860                               # the global name buffer
KIND_BYTE = 0x87E964                            # the byte after that buffer
BUFFER_SEED = 0x11                              # what the rig leaves there
KIND_SEED = 0x22                                # what the rig leaves in the next byte
CONTROL = 0x160                                 # the bytes of a control
TEXT = 0x110                                    # the bytes of a name
ENTRY_EAX = 0x5A5A0000                          # what the guard hands back
KEEP_EBX = 0x42424242                           # a register the run must keep
KEEP_ESI = 0x51525354                           # a register the run must keep
KEEP_EDI = 0x61626364                           # a register the run must keep
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """Raised by the hooked exit so the kind guard ends the call."""


class Case:
    """One set: the control, its kind, the name and the kind word."""

    def __init__(self, machine, kind=KIND, word=0x73, plant=3, control=True):
        self.control = machine.alloc(CONTROL) if control else 0
        self.name = machine.alloc(TEXT)
        self.kind = kind & 0xFFFFFFFF
        self.word = word & 0xFFFFFFFF
        self.plant = plant & 0xFFFFFFFF
        if self.control:
            machine.w32(self.control, self.kind)
            machine.w32(self.control + 4, self.plant)


def entry_stack():
    """The ESP machine.call starts FUN_00506910 at: a return word and three arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 16


def abort(claim):
    """The guard's three events, and None for the value: the run does not return."""
    line = LINE + 1 if claim == "line_wrong" else LINE
    text = ASSERT_TEXT + 4 if claim == "report_text_wrong" else ASSERT_TEXT
    address = ASSERT_RESULT + 4 if claim == "report_address_wrong" else ASSERT_RESULT
    events = [("line", line), ("report", text, address)]
    if claim == "error_path_returns":
        return events, 0
    code = 0 if claim == "exit_code_wrong" else 0xFFFFFFFF
    events.append(("exit", code))
    return events, None


def model(stack, case, claim=None):
    """The events game.exe should record and the value it should leave in EAX."""
    head = case.plant if claim == "kind_offset_wrong" else case.kind
    if head != KIND and claim != "kind_guard_dropped":
        return abort(claim)
    events = []
    dest = case.control + VIDEO if claim == "copy_dest_wrong" else case.control + NAME
    source = case.control if claim == "copy_src_wrong" else case.name
    count = COPY_GLOBAL if claim == "copy_count_wrong" else COPY_CONTROL
    if claim != "copy_control_dropped":
        events.append(("copy", dest, source, count))
    record = case.control + VIDEO + 4 if claim == "close_record_wrong" else case.control + VIDEO
    close = ("close", record)
    name = case.name if claim == "open_name_wrong" else case.control + NAME
    opened = case.control + NAME if claim == "open_record_wrong" else case.control + VIDEO
    kind = 0 if claim == "open_kind_wrong" else case.word
    opened_call = ("open", name, opened, kind)
    order = (opened_call, close) if claim == "open_before_close" else (close, opened_call)
    for event in order:
        dropped = {"close": "close_dropped", "open": "open_call_dropped"}[event[0]]
        if claim != dropped:
            events.append(event)
    if claim != "copy_global_dropped":
        length = COPY_CONTROL if claim == "copy_global_count_wrong" else COPY_GLOBAL
        events.append(("copy", BUFFER, case.name, length))
    return events, 0 if claim == "return_value_wrong" else 1


class World:
    """The rig: the six callees, each recording what it was handed."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(ADDRESS_CALL, self.on_line, 0)
        machine.hook(ASSERT_MSG, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        machine.hook(STRNCPY, self.on_copy, 0)
        machine.hook(CLOSE_SLOT, self.on_close, 1)
        machine.hook(OPEN_SLOT, self.on_open, 3)

    def reset(self, case):
        """Arm the rig with one case's answers."""
        self.events = []
        self.case = case
        self.machine.w32(BUFFER, 0)
        self.machine.mu.mem_write(KIND_BYTE, bytes((BUFFER_SEED,)))
        self.machine.mu.mem_write(KIND_BYTE + 1, bytes((KIND_SEED,)))

    def on_line(self, machine):
        self.events.append(("line", machine.arg(0)))
        return ASSERT_RESULT

    def on_report(self, machine):
        self.events.append(("report", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        self.events.append(("exit", machine.arg(0)))
        raise Fatal()

    def on_copy(self, machine):
        self.events.append(("copy", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0

    def on_close(self, machine):
        self.events.append(("close", machine.arg(0)))
        return 0

    def on_open(self, machine):
        self.events.append(("open", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0


def byte_expectation(case, claim):
    """The address and value the +0x87e964 byte is read back at."""
    address = KIND_BYTE + 1 if claim == "kind_byte_address_wrong" else KIND_BYTE
    value = BUFFER_SEED if claim == "kind_byte_dropped" else case.word & 0xFF
    return address, value


def verify(machine, world, case, claim=None):
    """One real set against the model, or against a bent model when claimed."""
    world.reset(case)
    sp = entry_stack()
    events, want = model(sp, case, claim)
    left_want = sp + 4 if claim == "stack_words_wrong" else sp + 16
    address, value = byte_expectation(case, claim)
    aborted = False
    got = 0
    try:
        got = machine.call(ADDR, case.control, case.name, case.word, limit=CALL_LIMIT,
                           regs={"eax": ENTRY_EAX, "ebx": KEEP_EBX, "esi": KEEP_ESI,
                                 "edi": KEEP_EDI})
    except Fatal:
        aborted = True
    diffs = []
    if world.events != events:
        diffs.append(f"the events were {world.events}, the model wants {events}")
    if (want is None) != aborted:
        diffs.append("the run aborted" if aborted else f"the run returned {got:#x}, the model aborts")
    if not aborted:
        if want is not None and got != want:
            diffs.append(f"EAX left at {got:#x}, the model wants {want:#x}")
        after = machine.read(address, 1)[0]
        if after != value:
            diffs.append(f"the byte at {address:#x} is {after:#x}, the model wants {value:#x}")
        left = machine.mu.reg_read(UC_X86_REG_ESP)
        if left != left_want:
            diffs.append(f"ESP left at {left:#x}, the model wants {left_want:#x}")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
        for register, wanted in ((UC_X86_REG_ESI, KEEP_ESI), (UC_X86_REG_EDI, KEEP_EDI),
                                 (UC_X86_REG_EBX, KEEP_EBX), (UC_X86_REG_EBP, 0)):
            if machine.mu.reg_read(register) != wanted:
                diffs.append(f"register {register:#x} moved (wanted {wanted:#x})")
    if diffs:
        raise CaseFailure("; ".join(diffs))


CLAIMS = (
    "kind_guard_dropped",
    "kind_offset_wrong",
    "line_wrong",
    "report_text_wrong",
    "report_address_wrong",
    "exit_code_wrong",
    "error_path_returns",
    "copy_dest_wrong",
    "copy_src_wrong",
    "copy_count_wrong",
    "copy_control_dropped",
    "close_dropped",
    "close_record_wrong",
    "open_name_wrong",
    "open_record_wrong",
    "open_kind_wrong",
    "open_call_dropped",
    "open_before_close",
    "copy_global_dropped",
    "copy_global_count_wrong",
    "kind_byte_address_wrong",
    "kind_byte_dropped",
    "return_value_wrong",
    "stack_words_wrong",
)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine, word=0x73),                                        # a Smacker kind
        Case(machine, word=0x70),                                        # a still kind
        Case(machine, word=0x0173),                                      # a high byte the store drops
        Case(machine, word=0),                                           # a zero kind word
        Case(machine, kind=8, word=0x73),                                # the wrong control kind
        Case(machine, kind=0, word=0x70),
        Case(machine, plant=9, kind=8),                                  # +4 carries the kind too
        Case(machine, kind=9, word=0x2200, plant=9),
    ]


def random_cases(rng, machine, count):
    """Random sets: the kind, the kind word and the planted dword."""
    cases = []
    for _ in range(count):
        kind = KIND if rng.randrange(8) else rng.randrange(0x100)
        cases.append(Case(machine, kind=kind, word=rng.randrange(0x10000),
                          plant=rng.choice((3, 9, 0, 0x7FFFFFFF))))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"control {case.control:#x}, kind {case.kind:#x}, +4 {case.plant:#x}, "
            f"name {case.name:#x}, word {case.word:#x}")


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
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}")
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_00506910 control_type9_movie_set")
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
                raise SystemExit(f"UNCATCHED FUN_00506910.{claim}")
            print(f"caught FUN_00506910.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()