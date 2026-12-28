# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's edit box filter setter FUN_004fdad0 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python editbox_set_filter.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 004fdad0

    004fdad0  TEST ECX,ECX                   ; a widget?
    004fdad2  JNZ 0x004fdaf0
    004fdad4  PUSH 0x79                      ; no: the assert helper, line 121
    004fdad6  CALL 0x00408090
    004fdadb  PUSH EAX
    004fdadc  PUSH 0x6cc837                  ; and the empty string it names
    004fdae1  CALL 0x00408a60
    004fdae6  ADD ESP,0xc                    ; those three words go together
    004fdae9  PUSH -0x1
    004fdaeb  CALL 0x00681e09                ; and the game stops there
    004fdaf0  CMP dword ptr [ECX],0x1        ; the widget's kind word must be 1
    004fdaf3  JZ 0x004fdaf9
    004fdaf5  PUSH 0x7b                      ; another kind: the same report, line 123
    004fdaf7  JMP 0x004fdad6                 ; joining it after its own helper call
    004fdaf9  MOV dword ptr [ECX + 0x268],EDX ; the filter's callback pointer
    004fdaff  RET

(`Disasm 004FDAD0..004FDB80`, 176 bytes, read on 2026-12-21; this function ends at the `RET` of
0x4fdaff and 0x4fdb00 starts the next one.) Fastcall ECX a widget and EDX the value. The word at
its +0 must be 1 and it must not be null: either way the game reports through the three calls
above, at line 0x79 for a null widget and at line 0x7b for any other kind, and stops with -1. A
widget of kind 1 takes EDX into its +0x268 and nothing else changes; EAX is not set on that path,
so whatever the caller left there comes back.

The report's three calls are the assert pair used across game.exe: `FUN_00408090` takes a line
number and answers a token, `FUN_00408a60` takes that token and a text (`0x6cc837`, the empty
string, as elsewhere), and `FUN_00681e09` ends the game on -1. Neither of the first two removes
its words: the `ADD ESP,0xc` after them is what does.

src-frontier.md:94 names this `editbox_set_filter`, "Kind 1: +0x268 = the value", and
chatdlg.md:335 lists its callers' settings at 0x441cc0 and 0x43fd43; `Disasm 0043FD10..0043FD80`
shows one of them handing a callback pointer in EDX next to setting the same widget's +0x26c
through `FUN_004fdb00`. `XrefsTo 004fdad0` lists fourteen sites, among them 0x4321f3 and
0x432235 in `FUN_00432100`, four in `FUN_00435580`'s neighbours and five in `FUN_00445ff0`.

A case lays out a widget block pattern-filled with its kind word at +0, another word at +4 so a
wrong offset shows, and two distinct words at +0x268 and +0x26c. The observables are the ordered
report log for a case that stops, whether it stopped, EAX at the end (the report's own answer on
a stopping case), every byte of the block and ECX/EDX plus EBX/ESI/EDI/EBP on one that returns.
`--mutation-check` plants one defect at a time in the model: `kind_check_dropped`,
`null_line_is_the_kind_line`, `kind_line_is_the_null_line`, `line_helper_skipped`,
`report_skipped`, `exit_value_zeroed`, `filter_offset_wrong`, `value_not_stored`,
`kind_read_from_the_wrong_offset`, `answer_clobbered` and `ret_leaves_a_word`.

A case that stops ends inside the report, so only the log, the stop itself, EAX and the block are
compared for it; the registers of a call that never returns are the stub's own business.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FDAD0
KIND = 1                          # the word at +0 that a widget of this setter carries
LINE_HELPER = 0x408090            # (one stack word, a line number); a bare RET
REPORT = 0x408A60                 # (two stack words, a token and a text); a bare RET
FATAL_EXIT = 0x681E09             # one stack word; the game does not come back
NULL_LINE = 0x79                  # what it reports for a null widget
KIND_LINE = 0x7B                  # and for a kind other than 1
EMPTY_TEXT = 0x6CC837             # the text those two reports name
FILTER_OFF = 0x268                # where EDX lands
TAG_OFF = 0x26C                   # its sibling FUN_004fdb00's field, planted beside it
KIND_WORD_OFF = 0x0               # the kind itself
NEIGHBOUR_WORD_OFF = 0x4          # another word of the widget, never read here
BLOCK_SIZE = 0x280

MASK32 = 0xFFFFFFFF
STOPPED_VALUE = -1 & MASK32       # what the game is told to stop with
LINE_ANSWER = 0xCAFE0001          # what the line helper answers for one case
REPORT_ANSWER = 0xF00DBEEF        # and what the report answers, which EAX then holds
KIND_WORD = 7                     # a word that is not the kind, next to one that is
# Registers a caller leaves behind. This function saves none of them.
INCOMING_EAX = 0x1D2ADA
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x4F64E0A
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0xBEEFBAAD


class Fatal(Exception):
    """Raised by the hooked exit, so a report ends the call as it does in the game."""


def fill(size, step):
    """The bytes a widget holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


def fixture(kind, value):
    """A widget block's bytes before the call: pattern, then the kind and the two words beside
    the filter's own field."""
    data = bytearray(fill(BLOCK_SIZE, 0x2A))
    for offset, word in ((KIND_WORD_OFF, kind), (NEIGHBOUR_WORD_OFF, KIND_WORD),
                         (FILTER_OFF, 0xFEEDFACE), (TAG_OFF, 0xCEEDBEEF)):
        data[offset:offset + 4] = (word & MASK32).to_bytes(4, "little")
    return bytes(data)


class Case:
    """One widget kind, the value handed over and whether the widget pointer is null."""

    def __init__(self, kind=KIND, value=0x43F9B0, null_widget=False):
        self.kind = kind & MASK32
        self.value = value & MASK32
        self.null_widget = null_widget

    def __repr__(self):
        widget = "null" if self.null_widget else f"kind {self.kind:#x}"
        return f"{widget}, value={self.value:#x}"


class Rig:
    """One emulator; the three report calls are hooked and the exit stops the run."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = ()
        self.stopped = False
        # Neither helper removes its words, so nstack is 0 for both; the exit takes its -1.
        self.machine.hook(LINE_HELPER, lambda current: self.on_line(current), 0)
        self.machine.hook(REPORT, lambda current: self.on_report(current), 0)
        self.machine.hook(FATAL_EXIT, lambda current: self.on_exit(current), 1)

    def on_line(self, machine):
        self.events += (("line", machine.arg(0)),)
        return LINE_ANSWER

    def on_report(self, machine):
        self.events += (("report", machine.arg(0), machine.arg(1)),)
        return REPORT_ANSWER

    def on_exit(self, machine):
        self.events += (("exit", machine.arg(0)),)
        self.stopped = True
        raise Fatal()

    def run(self, case):
        """Lay out the widget and call FUN_004fdad0 with it."""
        machine = self.machine
        widget = machine.alloc(BLOCK_SIZE + 16)
        machine.mu.mem_write(widget, fixture(case.kind, case.value))
        before = bytes(machine.read(widget, BLOCK_SIZE))
        self.events = ()
        self.stopped = False
        returned, stopped = INCOMING_EAX, False
        try:
            returned = machine.call(FUNC, ecx=0 if case.null_widget else widget,
                                    edx=case.value, limit=1000,
                                    regs={"eax": INCOMING_EAX, "ebx": INCOMING_EBX,
                                          "esi": INCOMING_ESI, "edi": INCOMING_EDI,
                                          "ebp": INCOMING_EBP})
        except Fatal:
            # The game stops inside the report, so EAX is whatever that left behind.
            stopped = True
            returned = machine.mu.reg_read(UC_X86_REG_EAX)
        read = machine.mu.reg_read
        return {
            "widget": widget,
            "before": before,
            "events": self.events,
            "stopped": stopped,
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "widget_after": bytes(machine.read(widget, BLOCK_SIZE)),
        }


# Removing nothing and returning leaves the stack where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def report_log(line):
    """The three entries a report leaves behind."""
    # The text is pushed last, so it is the report's first stack word and the token its second.
    return (("line", line), ("report", EMPTY_TEXT, LINE_ANSWER), ("exit", STOPPED_VALUE))


def kind_compared(case, mutation=None):
    """The kind word this function compares with 1; a port that read another of the widget's
    words finds one that is not the kind there."""
    if case.null_widget:
        return 0                                   # nothing to read, so it stops on the null test
    if mutation == "kind_read_from_the_wrong_offset":
        return KIND_WORD                           # +4
    return case.kind


def model(case, got, mutation=None):
    """What it does: a null widget reports at line 0x79 and any kind other than 1 reports at
    0x7b, both ending the game; a kind of 1 takes EDX into +0x268 and returns with EAX as it
    came. Nothing else is written."""
    if case.null_widget:
        stopping = True
        line = KIND_LINE if mutation == "null_line_is_the_kind_line" else NULL_LINE
    elif kind_compared(case, mutation) != KIND:
        stopping = mutation != "kind_check_dropped"     # one that stores any kind it is given
        line = NULL_LINE if mutation == "kind_line_is_the_null_line" else KIND_LINE
    else:
        stopping, line = False, 0

    events = ()
    if stopping:
        events = report_log(line)
        if mutation == "line_helper_skipped":            # one that reports without the line
            events = events[1:]
        elif mutation == "report_skipped":               # and one that skips the report itself
            events = (events[0], events[2])
        elif mutation == "exit_value_zeroed":
            events = events[:2] + (("exit", 0),)

    if stopping:
        block, answer = got["before"], REPORT_ANSWER   # nothing is written, EAX is the report's
    else:
        block = _stored_block(got, case.value, mutation)
        answer = 1 if mutation == "answer_clobbered" else INCOMING_EAX

    return {
        "events": events,
        "stopped": stopping,
        "eax": answer,
        "ecx": 0 if case.null_widget else got["widget"],
        "edx": case.value,
        "ebx": INCOMING_EBX,
        "esi": INCOMING_ESI,
        "edi": INCOMING_EDI,
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (4 if mutation == "ret_leaves_a_word" else 0),
        "eip": emu.RET_MAGIC,
        "widget_after": block,
    }


def _stored_block(got, value, mutation=None):
    """The block a correct call leaves: EDX in the widget's +0x268 and nothing else changed."""
    data = bytearray(got["before"])
    if mutation == "value_not_stored":                  # one that never writes
        return bytes(data)
    offset = TAG_OFF if mutation == "filter_offset_wrong" else FILTER_OFF
    data[offset:offset + 4] = (value & MASK32).to_bytes(4, "little")
    return bytes(data)


MUTATIONS = (
    "kind_check_dropped", "null_line_is_the_kind_line", "kind_line_is_the_null_line",
    "line_helper_skipped", "report_skipped", "exit_value_zeroed", "filter_offset_wrong",
    "value_not_stored", "kind_read_from_the_wrong_offset", "answer_clobbered",
    "ret_leaves_a_word",
)

# A case that stops ends inside the report, so only these are compared for it.
STOP_KEYS = ("events", "stopped", "eax", "widget_after")
KEYS = STOP_KEYS + ("ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        keys = STOP_KEYS if got["stopped"] else KEYS
        for key in keys:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


def fixed_cases():
    """A kind of 1, the kinds that stop the game with each of the two lines, a null widget and a
    kind whose neighbour word would be read instead."""
    return (
        Case(KIND, 0x43F9B0),
        Case(KIND, 0),                                  # the value itself zero
        Case(KIND, MASK32),                             # one read as negative
        Case(0, 0x43DB90),                              # kind 0 stops at line 0x7b
        Case(KIND_WORD, 0x43DB90),                      # and so does any other kind
        Case(MASK32, 0x1),
        Case(0, 0x43F9B0, null_widget=True),            # a null widget stops at line 0x79
        Case(KIND, 0x43F9B0, null_widget=True),
    )


def random_case(rng):
    kind = rng.choice((KIND, KIND, 0, 2, KIND_WORD, MASK32, rng.getrandbits(32)))
    value = rng.choice((0, 1, MASK32, rng.getrandbits(32), 0x43F9B0))
    return Case(kind, value, null_widget=rng.random() < 0.2)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} editbox_set_filter")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()