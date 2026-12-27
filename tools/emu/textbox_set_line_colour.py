# SPDX-License-Identifier: GPL-3.0-or-later
r"""textbox_set_line_colour against game.exe (FUN_004fbde0).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u textbox_set_line_colour.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004fbde0

FUN_004fbde0 sets the colour word of a kind-4 text box's lines
(frontend-text-box.md: `+0x48` the first line, each line holding five cell
pointers, a colour at `+0x14` and the next line at `+0x1c`; `+0x54` the line
count). `__fastcall`: ECX the box, EDX the line, one stack word (the colour)
and RET 4. Flow from the disassembly (0x4fbde0..0x4fbe8b):

- A null box reports line 0x368 and a box whose type word is not 4 reports
  0x369; both go through assert_caller_address FUN_00408090 (which hands back
  its own call site, 0x4fbdf1), the report FUN_00408a60 with the empty string
  0x6cc837 and exit -1 through FUN_00681e09.
- Line -1 writes the colour into every line of the chain; a null head just
  returns 1.
- Any other line must be at most `+0x54` (else line 0x378). The code walks
  the chain counting forward and requires the count to match exactly: a null
  head at line 0 reports 0x382, and an index the chain does not reach -
  including one equal to the count, which passes the first test and then runs
  off the end - reports 0x383. The colour lands at `+0x14` of that line.

The callers are FUN_004403f0 at 0x44057f and five further sites (0x437ca4,
0x437cee, 0x43a269, 0x43ac50, 0x43acc2; E8 byte scan of .text on
2026-12-24). The oracle builds the box and its line chain in fresh memory per
case, with every colour at a sentinel derived from the case's own, so any
written or missed word shows. The exit hook raises through the emulator like
the real process ending; the observables are the call trace (assert site and
line, report words, exit word), the final EAX/ESP, kept ESI/EDI/EBX and every
line's colour read back after the call. Ten mutants - `type_check_skipped`,
`all_lines_stop_early`, `index_one_based`, `writes_head_only`,
`count_bound_strict`, `negative_like_all`, `empty_head_zero_ok`,
`exit_word_zero`, `report_args_swapped` and `assert_site_wrong` - each
diverge on a fixed case (the self-check proves it) and are caught at the
default count and at `--count 1`. Checks game.exe only: d2d keeps its own
front end, no D2Win control list.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FBDE0                 # textbox_set_line_colour: ECX, EDX + colour, RET 4

ASSERT_RET = 0x408090           # hands back the address its CALL left
REPORT = 0x408A60               # the diagnostic; its caller clears three words
EXIT_STUB = 0x681E09            # exit(-1); one stack word

ASSERT_SITE = 0x4FBDF1          # what FUN_00408090 hands back here
REPORT_STRING = 0x6CC837        # the empty string
LINE_NULL_SELF = 0x368          # reported line per fatal condition
LINE_BAD_TYPE = 0x369
LINE_PAST_COUNT = 0x378
LINE_EMPTY_LIST = 0x382
LINE_COUNT_MISMATCH = 0x383

TYPE_WORD = 4                   # a kind-4 control
BOX_SIZE = 0xA0                 # the fields this function reads end at +0x5c
ROW_STRIDE = 0x20               # five cells, colour +0x14, next +0x1c
COLOUR_OFF = 0x14
NEXT_OFF = 0x1C

MASK = 0xFFFFFFFF
SENTINEL_XOR = 0xA5A5A5A5       # every line starts at colour ^ this constant
ESI_KEEP = 0xE51E51E5           # the indexed branch pushes and pops ESI only
EDI_KEEP = 0xED1ED1ED
EBX_KEEP = 0xEB3EB3EB

# call() with one stack word leaves the return word at BASE - 8; RET 4 ends
# twelve bytes above it.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 8
EXIT_ESP = ENTRY_SP + 8         # where a successful call leaves the stack top

CALL_LIMIT = 500                # no loops outside the line chain (<= a few steps)


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


class CaseFailure(Exception):
    pass


def model(case, defect=None):
    """The events, the final EAX and the written lines; a claim bends one."""
    def fatal(line):
        site = 0x4FBDEC if defect == "assert_site_wrong" else ASSERT_SITE
        report = (site, REPORT_STRING) if defect == "report_args_swapped" \
            else (REPORT_STRING, site)
        exit_word = 0 if defect == "exit_word_zero" else MASK
        return [("assert", site, line), ("report", *report),
                ("exit", exit_word)]

    index = case["index"]
    rows = case["rows"]
    count = case.get("count", rows)
    if case.get("null_self"):
        return fatal(LINE_NULL_SELF), None, None
    if case.get("type_word", TYPE_WORD) != TYPE_WORD \
            and defect != "type_check_skipped":
        return fatal(LINE_BAD_TYPE), None, None
    if index == -1:
        written = rows - 1 if defect == "all_lines_stop_early" else rows
        return [], 1, set(range(max(written, 0)))
    past = index >= count if defect == "count_bound_strict" else index > count
    if past:
        return fatal(LINE_PAST_COUNT), None, None
    if index < -1:
        if defect == "negative_like_all":
            return [], 1, set(range(rows))
        return fatal(LINE_COUNT_MISMATCH), None, None
    if index == 0:
        if rows == 0 and defect != "empty_head_zero_ok":
            return fatal(LINE_EMPTY_LIST), None, None
        return [], 1, {0} if rows else set()
    target = index - 1 if defect == "index_one_based" else index
    if defect == "writes_head_only":
        target = 0
    if target >= rows:
        return fatal(LINE_COUNT_MISMATCH), None, None
    return [], 1, {target}


def build(machine, case):
    """A fresh box with its line chain; returns (box, [line addresses])."""
    rows = case["rows"]
    block = machine.alloc(BOX_SIZE + max(rows, 1) * ROW_STRIDE)
    machine.w32(block, case.get("type_word", TYPE_WORD) & MASK)
    lines = []
    for number in range(rows):
        line = block + BOX_SIZE + number * ROW_STRIDE
        if number + 1 < rows:
            machine.w32(line + NEXT_OFF, line + ROW_STRIDE)
        else:
            machine.w32(line + NEXT_OFF, 0)
        machine.w32(line + COLOUR_OFF,
                    (case["colour"] & MASK) ^ SENTINEL_XOR)
        lines.append(line)
    machine.w32(block + 0x48, lines[0] if lines else 0)
    machine.w32(block + 0x54, case.get("count", rows))
    return block, lines


class Rig:
    """Hooks the assert trio; every other observable is memory and registers."""

    def __init__(self, machine):
        self.events = []
        machine.hook(ASSERT_RET, self.assert_ret, 0)
        machine.hook(REPORT, self.report, 0)
        machine.hook(EXIT_STUB, self.exit_stub, 1)

    def assert_ret(self, machine):
        site = machine.r32(machine.mu.reg_read(UC_X86_REG_ESP))
        self.events.append(("assert", site, machine.arg(0) & MASK))
        return site                             # the pushed EAX of the report

    def report(self, machine):
        self.events.append(("report", machine.arg(0) & MASK,
                            machine.arg(1) & MASK))
        return 0                                # its caller clears three words

    def exit_stub(self, machine):
        self.events.append(("exit", machine.arg(0) & MASK))
        raise Fatal(machine.arg(0) & MASK)


def fixed_cases():
    """Every line at -1, lines 0 and the middle, an index equal to the count,
    one past it, a negative one, an empty box's head and all-lines, a wrong
    type word and a null box."""
    return [
        {"rows": 3, "index": -1, "colour": 0x12345678},
        {"rows": 3, "index": 0, "colour": 0xFFEE0001},
        {"rows": 4, "index": 2, "colour": 0xABCDFF00},
        {"rows": 2, "index": 2, "colour": 7},
        {"rows": 2, "index": 5, "colour": 0xDEADBEEF},
        {"rows": 2, "index": -2, "colour": 9},
        {"rows": 0, "index": 0, "colour": MASK},
        {"rows": 0, "index": -1, "colour": 3},
        {"rows": 2, "index": 1, "colour": 11, "type_word": 7},
        {"rows": 2, "index": 0, "colour": 5, "null_self": True},
    ]


def random_case(rng):
    rows = rng.randrange(0, 6)
    picks = [-1, 0]
    if rows:
        picks += list(range(1, rows + 3)) + [-2 - rng.randrange(3)]
    case = {"rows": rows, "index": rng.choice(picks),
            "colour": rng.choice([rng.getrandbits(32), 0, MASK])}
    if rng.random() < 0.1:
        case["type_word"] = rng.choice([0, 5, TYPE_WORD + 1])
    return case


def describe(case):
    return (f"rows={case['rows']} index={case['index']} "
            f"type={case.get('type_word', TYPE_WORD)}")


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when a claim is given."""
    box, lines = build(machine, case)
    rig.events = []
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events, want_eax, want_written = model(case, mutation)

    ecx = 0 if case.get("null_self") else box
    exited = False
    try:
        eax = machine.call(FUNC, case["colour"], ecx=ecx, edx=case["index"],
                           regs={"esi": ESI_KEEP, "edi": EDI_KEEP,
                                 "ebx": EBX_KEEP}, limit=CALL_LIMIT)
    except Fatal:
        exited = True
    if exited != (want_eax is None):
        raise CaseFailure(f"{label}: the call {'exited' if exited else 'returned'},"
                          f" the model says {'exit' if want_eax is None else 'return'}")
    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if not exited:
        if eax != want_eax:
            raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")
        for number, line in enumerate(lines):
            written = want_written is not None and number in want_written
            want = (case["colour"] & MASK) if written \
                else (case["colour"] & MASK) ^ SENTINEL_XOR
            got = machine.r32(line + COLOUR_OFF)
            if got != want:
                raise CaseFailure(f"{label}: line {number} colour is {got:#x},"
                                  f" want {want:#x}")
        for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP),
                          (UC_X86_REG_EBX, EBX_KEEP)):
            got = machine.mu.reg_read(reg)
            if got != keep:
                raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"{label}: the call did not return")
        sp = machine.mu.reg_read(UC_X86_REG_ESP)
        if sp != EXIT_ESP:
            raise CaseFailure(f"{label}: ESP {sp:#x}, RET 4 wants {EXIT_ESP:#x}")


CLAIMS = (
    "type_check_skipped",
    "all_lines_stop_early",
    "index_one_based",
    "writes_head_only",
    "count_bound_strict",
    "negative_like_all",
    "empty_head_zero_ok",
    "exit_word_zero",
    "report_args_swapped",
    "assert_site_wrong",
)


def main():
    parser = argparse.ArgumentParser(description="the text box line colour setter")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} textbox_set_line_colour")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()