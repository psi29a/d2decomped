# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0041D010 (debug_mem_handle_report), the Debug Memory report.

    cd tools/emu && .venv/bin/python debug_mem_handle_report.py --exe <game.exe> --mutation-check

# gaps-runs: 0041d010

Two stack words, a tag and an optional detail string; ret 8 (source-frontier.md
"slog_destroy"). When the subsystem flag 0x779204 is clear it is set to 1 and
the registry helper FUN_00414f10 runs with "Internal", "Debug Memory", 0 and
the address of 0x779200; a null answer there ends the function at once. The
tag goes into a 256-byte frame buffer through FUN_00413a40, alone as "%s" or,
with a non-empty detail, as "%s (%s)". With 0x77909c clear the text and -3 go
to the error reporter FUN_0041caf0 under code 0x8510007f with the words 0, 1
and 1; with it set, wsprintfA writes "Storm Error : handle never released --
%s\\n" into the frame and OutputDebugStringA sends it. The only caller is the
handle check FUN_0041d1e0, which slog_destroy runs for "HSLOG". Checked
against game.exe only; d2d has no Debug Memory subsystem.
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
    "init_defaults_wrong",
    "subsystem_out_wrong",
    "empty_detail_goes_two_arg",
    "detail_dropped",
    "format_size_wrong",
    "reporter_flag_inverted",
    "report_code_wrong",
    "report_line_word_wrong",
    "init_needed_when_set",
    "null_subsystem_still_reports",
    "debug_prefix_missing",
    "ods_newline_dropped",
)

FUNC = 0x41D010                 # tag and detail on the stack; ret 8
NAME = "debug_mem_handle_report"
INIT_HELPER = 0x414F10          # ("Internal", "Debug Memory", 0, &0x779200); RET 0x10
FORMAT = 0x413A40               # (buffer, size, format, ...), caller pops, plain RET
REPORTER = 0x41CAF0             # (code, text, line, 0, 1, 1); RET 0x18
INIT_FLAG_AT = 0x779204         # the subsystem's initialised flag
SUBSYS_AT = 0x779200            # the helper's answer: the subsystem pointer word
OUT_FLAG_AT = 0x77909C          # clear: the reporter; set: the debug string
KEY_STR = 0x6CECB0              # "Internal"
NAME_STR = 0x6CECBC             # "Debug Memory"
FMT_ONE = 0x6FFC58              # "%s"
FMT_TWO = 0x6CF380              # "%s (%s)"
PREFIX_STR = 0x6CF354           # "Storm Error : handle never released -- %s\n"
REPORT_CODE = 0x8510007F        # the error reporter's code for this report
LINE_WORD = 0xFFFFFFFD          # the text's line/kind word: -3 as an unsigned dword
WSPRINTF_SLOT = 0x6CC468        # the IAT slot; wsprintfA(dest, format, ...)
ODS_SLOT = 0x6CC200             # the IAT slot; OutputDebugStringA(text), RET 4
BUF_REL = -0x104                # the message buffer in the frame
OUT_REL = -0x1CC                # the wsprintf destination in the frame
PREFIX = "Storm Error : handle never released -- "


def base():
    """The stack top machine.call starts at; the function's ret 8 restores it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Case:
    """One run: the two global flags and what each helper answers or formats."""

    def __init__(self, initialized=False, subsystem=0x414141, out_flag=0,
                 tag="HSLOG", detail=None):
        self.initialized = initialized
        self.subsystem = subsystem & 0xFFFFFFFF
        self.out_flag = out_flag & 0xFFFFFFFF
        self.tag = tag
        self.detail = detail

    def plant(self, machine):
        """The two globals and the tag and detail strings."""
        machine.w32(INIT_FLAG_AT, 1 if self.initialized else 0)
        machine.w32(SUBSYS_AT, self.subsystem if self.initialized else 0x5A5A5A5A)
        machine.w32(OUT_FLAG_AT, self.out_flag)
        self.tag_ptr = machine.alloc(len(self.tag) + 1)
        machine.mu.mem_write(self.tag_ptr, self.tag.encode("latin-1") + b"\0")
        if self.detail is None:
            self.detail_ptr = 0
        else:
            self.detail_ptr = machine.alloc(len(self.detail) + 1)
            machine.mu.mem_write(self.detail_ptr, self.detail.encode("latin-1") + b"\0")


class Rig:
    """Every helper recorded; the two import slots answer from our side."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = Case()
        machine.slots[machine.r32(WSPRINTF_SLOT)] = ("wsprintfA", self.on_wsprintf)
        machine.slots[machine.r32(ODS_SLOT)] = ("OutputDebugStringA", self.on_ods)
        machine.hook(INIT_HELPER, self.on_init, 4)
        machine.hook(FORMAT, self.on_format, 0)
        machine.hook(REPORTER, self.on_report, 6)

    def arm(self, case):
        self.case = case

    def on_init(self, machine):
        out_ptr = machine.arg(3)
        answer = self.case.subsystem
        machine.w32(out_ptr, answer)           # the real helper always writes its out
        self.events.append(("init", machine.arg(0), machine.arg(1), machine.arg(2), out_ptr))
        return 1

    def on_format(self, machine):
        ebp = machine.mu.reg_read(UC_X86_REG_EBP)
        fmt = machine.arg(2)                    # the pushed string's address itself
        tag_text = machine.cstr(machine.arg(3))
        if fmt == FMT_TWO:
            text = tag_text + " (" + machine.cstr(machine.arg(4)) + ")"
        else:
            text = tag_text
        machine.mu.mem_write(machine.arg(0), text.encode("latin-1") + b"\0")
        event = ("format", (machine.arg(0) - ebp) & 0xFFFFFFFF, machine.arg(1), fmt, tag_text)
        if fmt == FMT_TWO:
            event += (machine.cstr(machine.arg(4)),)
        self.events.append(event)
        return len(text)

    def on_report(self, machine):
        self.events.append(("report", machine.arg(0), machine.cstr(machine.arg(1)),
                            machine.arg(2), machine.arg(3), machine.arg(4), machine.arg(5)))
        return 0

    def on_wsprintf(self, machine):
        ebp = machine.mu.reg_read(UC_X86_REG_EBP)
        src_text = machine.cstr(machine.arg(2))
        text = PREFIX + src_text + "\n"
        machine.mu.mem_write(machine.arg(0), text.encode("latin-1") + b"\0")
        self.events.append(("wsprintf", (machine.arg(0) - ebp) & 0xFFFFFFFF,
                            machine.arg(1), src_text))
        return len(text), 0

    def on_ods(self, machine):
        self.events.append(("debug_string", machine.cstr(machine.arg(0))))
        return 0, 1


def plan(case, mutation=None):
    """The events game.exe's own code produces; one expectation bends per claim."""
    events = []
    needs_init = not case.initialized or mutation == "init_needed_when_set"
    if needs_init:
        out_ptr = SUBSYS_AT + 4 if mutation == "subsystem_out_wrong" else SUBSYS_AT
        default_word = 1 if mutation == "init_defaults_wrong" else 0
        key_str = KEY_STR
        events.append(("init", key_str, NAME_STR, default_word, out_ptr))
    if case.subsystem == 0 and mutation != "null_subsystem_still_reports":
        return events                          # a null answer ends the function

    two_arg = (case.detail is not None and case.detail != ""
               or mutation == "empty_detail_goes_two_arg")
    if two_arg:
        fmt, detail_text = FMT_TWO, (case.detail if case.detail is not None else "")
    else:
        fmt, detail_text = FMT_ONE, None
    if mutation == "detail_dropped":
        fmt, detail_text = FMT_ONE, None
    if mutation == "empty_detail_goes_two_arg" and case.detail in (None, ""):
        fmt, detail_text = FMT_TWO, ""
    size = 0x1FF if mutation == "format_size_wrong" else 0x100
    tag_text = case.tag
    format_event = ("format", BUF_REL & 0xFFFFFFFF, size, fmt, tag_text)
    if fmt == FMT_TWO:
        format_event += (detail_text,)
    events.append(format_event)

    text = tag_text if detail_text is None or mutation == "detail_dropped" \
        else f"{tag_text} ({detail_text})"
    use_reporter = case.out_flag == 0
    if mutation == "reporter_flag_inverted":
        use_reporter = not use_reporter
    if use_reporter:
        code = 0x85100084 if mutation == "report_code_wrong" else REPORT_CODE
        line_word = 0xFFFFFFFE if mutation == "report_line_word_wrong" else LINE_WORD
        events.append(("report", code, text, line_word, 0, 1, 1))
    else:
        prefix = "" if mutation == "debug_prefix_missing" else PREFIX
        newline = "" if mutation == "ods_newline_dropped" else "\n"
        events.append(("wsprintf", OUT_REL & 0xFFFFFFFF, PREFIX_STR, text))
        events.append(("debug_string", prefix + text + newline))
    return events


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
    machine.call(FUNC, case.tag_ptr, case.detail_ptr, limit=200000)
    mu = machine.mu
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want_events)}")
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
        Case(),                                              # lazy init, then the reporter
        Case(detail="leak"),                                 # the two-argument format
        Case(out_flag=1),                                    # the debug string instead
        Case(initialized=True),                              # no helper, straight report
        Case(subsystem=0),                                   # a null answer ends it all
        Case(detail=""),                                     # an empty detail stays "%s"
    ]


def random_cases(rng, count):
    """Flag settings and strings of their own."""
    cases = []
    for _ in range(count):
        detail = rng.choice([None, "", "leak", "handle 0x40", "unit test"])
        cases.append(Case(
            initialized=rng.random() < 0.5,
            subsystem=rng.choice([0, rng.getrandbits(32)]),
            out_flag=rng.choice([0, 1]),
            tag=rng.choice(["HSLOG", "SFILE", "D2CMP"]),
            detail=detail))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"initialized {case.initialized}, subsystem {case.subsystem:#x}, "
            f"out flag {case.out_flag:#x}, tag {case.tag!r}, detail {case.detail!r}")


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