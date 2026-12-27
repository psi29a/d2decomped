# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00401100 (crash_report_open), the crash report's file open.

    cd tools/emu && .venv/bin/python crash_report_open.py --exe <game.exe> --mutation-check

# gaps-runs: 00401100

thiscall, ECX the report object (+4 the FILE *, +8 its path, +0x408 its
folder) and one stack word the file name (crash-report.md "Where the report
goes"; FUN_004082e0 passes "Crash.txt"). The local time comes from _time64
then _localtime64_s. An empty root (the byte at 0x992708) first takes the
temp path (FUN_004044f0) and FUN_004040b0 — bugs.md #147: the BlizzardError
append lands on the root's start, losing the temp path. The folder is
"%s/%04d-%02d-%02d %02d.%02d.%02d" of the root and the time parts, formatted
into +0x408 by FUN_004041f0 (EDI the buffer, ESI the size, __vsnprintf with
the last byte cleared); its length must leave room in 0x400 bytes. Then
FUN_004045f0 makes the folder, "%s/%s" builds the file path into +8 and
FUN_004043c0 opens it (_wfopen "w"); the FILE * is stored at +4 and the
function answers whether it was set. Every failure returns false silently —
no assert triad here. Checked against game.exe only; d2d's crash reports are
Sentry's.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_ESI,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "root_check_inverted",
    "temp_answer_ignored",
    "blizzerr_answer_ignored",
    "blizzerr_wrong_buffer",
    "year_offset_wrong",
    "month_slot_wrong",
    "folder_len_gate_off_by_one",
    "path_len_gate_ignored",
    "mkdir_answer_ignored",
    "fmt_dest_swapped",
    "open_result_inverted",
    "file_handle_not_stored",
)

FUNC = 0x401100                 # thiscall, one stack word (the name), ret 4
NAME = "crash_report_open"
ROOT = 0x992708                 # the root folder's first byte gates the temp path
TIME64_THUNK = 0x68568B         # _time64 wrapper: caller cleans its push, plain RET
LOCALTIME = 0x6856E9            # _localtime64_s(tm, time), plain RET, caller add esp
TEMP_PATH = 0x4044F0            # the temp path into the root; bool answer, plain RET
BLIZZERR = 0x4040B0             # custom EDX the root; bool answer, plain RET
FMT = 0x4041F0                  # EDI buffer, ESI size, fmt + args on the stack, plain RET
MKDIR = 0x4045F0                # (folder path), RET 4: bool answer
OPEN_FILE = 0x4043C0            # (file path), RET 4: the FILE * or 0
FORMAT_FOLDER = 0x6FF950        # "%s/%04d-%02d-%02d %02d.%02d.%02d"
FORMAT_PATH = 0x6FF974          # "%s/%s"
FOLDER_AT = 0x408               # [obj+0x408]: the folder buffer
PATH_AT = 8                     # [obj+8]: the file path buffer
FILE_AT = 4                     # [obj+4]: the FILE *


def base():
    """The stack top machine.call starts at; the function's ret 4 restores it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Case:
    """One run: an object, a name and the answer each gate gives."""

    def __init__(self, root_present=True, temp_answer=1, blizzerr_answer=1,
                 mkdir_answer=1, fmt_folder_len=5, fmt_path_len=9, file_value=0xF1E0):
        self.root_present = root_present
        self.temp_answer = temp_answer & 0xFF
        self.blizzerr_answer = blizzerr_answer & 0xFF
        self.mkdir_answer = mkdir_answer & 0xFF
        self.fmt_folder_len = fmt_folder_len & 0xFFFFFFFF
        self.fmt_path_len = fmt_path_len & 0xFFFFFFFF
        self.file_value = file_value & 0xFFFFFFFF
        # six words of a struct tm, distinct so a wrong slot shows
        self.tm_words = (13, 41, 9, 23, 112, 126)

    def plant(self, machine):
        """The object, the name string and the root's first byte."""
        self.obj_ptr = machine.alloc(0x810)
        machine.mu.mem_write(self.obj_ptr, bytes(0x810))
        self.name_ptr = machine.alloc(16)
        machine.mu.mem_write(self.name_ptr, b"Crash.txt\0")
        machine.mu.mem_write(ROOT, b"\x43" if self.root_present else b"\x00")


class Rig:
    """Every callee recorded and answered; nothing asserts in this function."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = Case()
        machine.hook(TIME64_THUNK, self.on_time64, 0)
        machine.hook(LOCALTIME, self.on_localtime, 0)
        machine.hook(TEMP_PATH, self.on_temp_path, 0)
        machine.hook(BLIZZERR, self.on_blizzerr, 0)
        machine.hook(FMT, self.on_fmt, 0)
        machine.hook(MKDIR, self.on_mkdir, 1)
        machine.hook(OPEN_FILE, self.on_open, 1)

    def arm(self, case):
        self.case = case

    def on_time64(self, machine):
        self.events.append(("time64",))
        return 0x66B3A000

    def on_localtime(self, machine):
        tm = machine.arg(0)
        for index, word in enumerate(self.case.tm_words):
            machine.w32(tm + 4 * index, word)
        self.events.append(("localtime",))
        return 0

    def on_temp_path(self, machine):
        self.events.append(("temp_path",))
        return self.case.temp_answer

    def on_blizzerr(self, machine):
        self.events.append(("blizzerr", machine.mu.reg_read(UC_X86_REG_EDX)))
        return self.case.blizzerr_answer

    def on_fmt(self, machine):
        fmt = machine.arg(0)
        edi = machine.mu.reg_read(UC_X86_REG_EDI)
        esi = machine.mu.reg_read(UC_X86_REG_ESI)
        if fmt == FORMAT_FOLDER:
            args = tuple(machine.arg(i) for i in range(9))
            self.events.append(("fmt1", edi, esi) + args)
            return self.case.fmt_folder_len
        args = tuple(machine.arg(i) for i in range(3))
        self.events.append(("fmt2", edi, esi) + args)
        return self.case.fmt_path_len

    def on_mkdir(self, machine):
        self.events.append(("mkdir", machine.arg(0)))
        return self.case.mkdir_answer

    def on_open(self, machine):
        self.events.append(("open", machine.arg(0)))
        return self.case.file_value


def plan(case, mutation=None):
    """The events game.exe's own code produces; one expectation bends per claim."""
    tmw = case.tm_words
    events = [("time64",), ("localtime",)]

    fill_root = case.root_present if mutation == "root_check_inverted" \
        else not case.root_present                      # the byte at 0x992708 is empty
    if fill_root:
        events.append(("temp_path",))
        if case.temp_answer == 0 and mutation != "temp_answer_ignored":
            return events, 0
        blizz_payload = 0x992B08 if mutation == "blizzerr_wrong_buffer" else ROOT
        events.append(("blizzerr", blizz_payload))
        if case.blizzerr_answer == 0 and mutation != "blizzerr_answer_ignored":
            return events, 0

    year = tmw[5] + (0x76D if mutation == "year_offset_wrong" else 0x76C)
    month_slot = tmw[3] + 1 if mutation == "month_slot_wrong" else tmw[4] + 1
    dest_swapped = mutation == "fmt_dest_swapped"
    folder_ptr = case.obj_ptr + (FOLDER_AT if not dest_swapped else PATH_AT)
    path_ptr = case.obj_ptr + (PATH_AT if not dest_swapped else FOLDER_AT)
    events.append(("fmt1", folder_ptr, 0x400, FORMAT_FOLDER, ROOT, year,
                   month_slot, tmw[3], tmw[2], tmw[1], tmw[0], 0))
    limit = 0x401 if mutation == "folder_len_gate_off_by_one" else 0x400
    if case.fmt_folder_len + 1 > limit:
        return events, 0

    events.append(("mkdir", folder_ptr))
    if case.mkdir_answer == 0 and mutation != "mkdir_answer_ignored":
        return events, 0

    events.append(("fmt2", path_ptr, 0x400, FORMAT_PATH, folder_ptr, case.name_ptr))
    if case.fmt_path_len + 1 > 0x400 and mutation != "path_len_gate_ignored":
        return events, 0

    events.append(("open", path_ptr))
    ok = 1 if case.file_value != 0 else 0
    if mutation == "open_result_inverted":
        ok = 1 - ok
    return events, ok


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
    want_events, want_ok = plan(case, claim)
    result = machine.call(FUNC, case.name_ptr, ecx=case.obj_ptr, limit=200000)
    mu = machine.mu
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want_events)}")
    if (result & 0xFF) != want_ok:
        diffs.append(f"the answer was {result & 0xFF:#x}, the model wants {want_ok:#x}")
    reached_open = any(event[0] == "open" for event in rig.events)
    stored = machine.r32(case.obj_ptr + FILE_AT)
    want_stored = 0 if (reached_open and claim == "file_handle_not_stored") \
        else case.file_value
    if reached_open and stored != want_stored:
        diffs.append(f"[obj+4] holds {stored:#x}, the model wants {want_stored:#x}")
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
        Case(),                                        # the happy path, root present
        Case(root_present=False),                      # empty root: temp then BlizzardError
        Case(root_present=False, temp_answer=0),       # the temp path fails
        Case(root_present=False, blizzerr_answer=0),   # the append fails
        Case(mkdir_answer=0),                          # the folder is not made
        Case(fmt_folder_len=0x400),                    # the folder overflows 0x400
        Case(fmt_path_len=0x400),                      # the file path overflows 0x400
        Case(file_value=0),                            # _wfopen answers null
    ]


def random_cases(rng, count):
    """Objects and answers of their own."""
    cases = []
    for _ in range(count):
        cases.append(Case(
            root_present=rng.random() < 0.5,
            temp_answer=rng.choice([0, 1]), blizzerr_answer=rng.choice([0, 1]),
            mkdir_answer=rng.choice([0, 1]),
            fmt_folder_len=rng.choice([1, 5, 0x3FE, 0x3FF, 0x400, 0x401]),
            fmt_path_len=rng.choice([1, 9, 0x3FF, 0x400, 0x500]),
            file_value=rng.choice([0, 0xF1E0, rng.getrandbits(32)])))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"root {case.root_present}, temp {case.temp_answer:#x}, "
            f"blizzerr {case.blizzerr_answer:#x}, mkdir {case.mkdir_answer:#x}, "
            f"lens {case.fmt_folder_len:#x}/{case.fmt_path_len:#x}, "
            f"file {case.file_value:#x}")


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