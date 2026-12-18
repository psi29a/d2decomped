# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00660cb0 (belt_record_copy) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python belt_record_copy.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00660cb0

FUN_00660cb0 copies one 0x108-byte record out of the belts table. Three
stack words: the belt row in [EBP+8], the resolution in [EBP+0xc] and the
destination in [EBP+0x10], ending on `RET 0xc`. XrefsTo measured seven call
sites in six functions (2026-12-17); the table base comes from the global at
0x96d4f8, written by belts_txt_load (FUN_00660290) and read again by
belts_free and belt_box_rect.

The body forms base + row * 0x108 and halts on assert line 0x83 through the
reporter (0x408090 for the site, 0x408a60 with the empty string 0x6cc837,
then exit -1) when that sum is 0. The source is base + (row + res * 7) *
0x108 — the same row + res x 7 stride belt_box_rect uses — and MOVSD.REP
copies 0x42 dwords, the whole record, to the destination. EAX comes back as
the resolution, ECX as 0 after the string move, EDX as the table base.

Callers pass the item_belt_index row (belt_spill_items, FUN_0063c600), row 2
for the no-belt case, or [0x722354] with the resolution [0x7a5218] (the two
belt UI functions), and read the numboxes byte at record offset +4.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x660CB0
BELTS_TABLE_GLOBAL = 0x96D4F8       # the base belts_txt_load stores
LINE_SITE = 0x408090                # assert line in, site dword out
REPORT = 0x408A60                   # (text, site) reporter
EXIT = 0x681E09                     # exit(code)
EMPTY_TEXT = 0x6CC837
ABORT_LINE = 0x83
EXIT_CODE = 0xFFFFFFFF
RECORD_SIZE = 0x108
RECORD_DWORDS = 0x42
ROWS = 24                           # the table this test scripts
GUARD_SIZE = 4
GUARD_FILL = 0xC7
OUT_FILL = 0x9E                     # the incoming bytes of the destination
LIMIT = 400
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000   # entry ESP sits 16 below; RET 0xc
                                                   # pops the return word and the args


def RECORD_ROWS_LEFT(b):
    return ROWS - 7 * b


class FatalAbort(Exception):
    """The exit call ran: the halt path was taken."""


class Rig:
    """Hooks the reporter so a halt is observed as an event with its arguments."""

    def __init__(self, machine):
        self.line = None
        self.site = None
        self.text = None
        self.reported_site = None
        self.code = None
        machine.hook(LINE_SITE, self.on_line, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 0)

    def reset(self):
        self.line = self.site = self.text = self.reported_site = self.code = None

    def on_line(self, e):
        self.line = e.arg(0)
        self.site = 0x5AA50000 + (e.arg(0) & 0xFFFF)
        return self.site

    def on_report(self, e):
        self.text = e.arg(0)
        self.reported_site = e.arg(1)
        return 0

    def on_exit(self, e):
        self.code = e.arg(0)
        raise FatalAbort()


def row_bytes(row):
    """The deterministic pattern of one table row."""
    return bytes(((row * 13 + i * 7) & 0xFF) for i in range(RECORD_SIZE))


def scenario(machine, case):
    """Script the table, the global, and a pre-filled destination with a guard."""
    if case["base_zero"]:
        machine.w32(BELTS_TABLE_GLOBAL, 0)
        case["table"] = 0
        case["before"] = []
    else:
        table = machine.alloc(RECORD_SIZE * ROWS)
        for row in range(ROWS):
            machine.mu.mem_write(table + row * RECORD_SIZE, row_bytes(row))
        machine.w32(BELTS_TABLE_GLOBAL, table)
        case["table"] = table
        case["before"] = [(table, machine.read(table, RECORD_SIZE * ROWS))]
    block = machine.alloc(RECORD_SIZE + GUARD_SIZE)
    case["out"] = block
    machine.mu.mem_write(block, bytes([OUT_FILL]) * RECORD_SIZE)
    machine.mu.mem_write(block + RECORD_SIZE, bytes([GUARD_FILL]) * GUARD_SIZE)
    case["guard"] = bytes([GUARD_FILL]) * GUARD_SIZE


def stock_row(case):
    """The record index the stock body copies: row + res * 7, wrapped to 32 bits."""
    return (case["a"] + 7 * case["b"]) & 0xFFFFFFFF


def predict(case):
    """What must happen, from inputs only."""
    if (case["table"] + case["a"] * RECORD_SIZE) & 0xFFFFFFFF == 0:
        return ("halt", ABORT_LINE)
    row = stock_row(case)
    return ("copy", row, row_bytes(row), case["guard"])


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    if name == "null_base_ok":                      # a zero base copies instead of halting
        if (case["table"] + case["a"] * RECORD_SIZE) & 0xFFFFFFFF == 0:
            row = stock_row(case)
            return ("copy", row, row_bytes(row), case["guard"])
        return predict(case)
    if name == "halt_line_wrong":
        if (case["table"] + case["a"] * RECORD_SIZE) & 0xFFFFFFFF == 0:
            return ("halt", 0x84)
        return predict(case)
    if name == "halt_only_when_belt_zero":          # the row alone drives the halt
        if case["a"] == 0:
            return ("halt", ABORT_LINE)
        return predict(case)
    if (case["table"] + case["a"] * RECORD_SIZE) & 0xFFFFFFFF == 0:
        return predict(case)
    row = stock_row(case)
    if name == "stride_plus_one":                   # one row too far
        row += 1
    elif name == "stride_no_seven":                 # the resolution adds without the 7x
        row = (case["a"] + case["b"]) & 0xFFFFFFFF
    elif name == "stride_b_only":                   # the belt row drops out of the index
        row = (7 * case["b"]) & 0xFFFFFFFF
    elif name == "stride_seven_on_a":               # the 7 lands on the belt row
        row = (7 * case["a"] + case["b"]) & 0xFFFFFFFF
    elif name == "src_is_base":                     # the index drops out
        row = 0
    out = bytearray(row_bytes(row))
    guard = case["guard"]
    if name == "copy_dwords_65":                    # the last dword of the record stays put
        out[RECORD_SIZE - 4:] = bytes([OUT_FILL]) * 4
    elif name == "copy_dwords_67":                  # the move runs four bytes past the record
        guard = row_bytes(row + 1)[:GUARD_SIZE]
    return ("copy", row, bytes(out), guard)


MUTATIONS = {
    "null_base_ok": "a zero base + row copies instead of halting on line 0x83",
    "halt_line_wrong": "the halt reports line 0x84 instead of 0x83",
    "halt_only_when_belt_zero": "the halt tests the belt row alone, without the base",
    "stride_plus_one": "the record index carries one extra row",
    "stride_no_seven": "the resolution index is not multiplied by 7",
    "stride_b_only": "the belt row drops out of the record index",
    "stride_seven_on_a": "the 7 stride lands on the belt row instead of the resolution",
    "src_is_base": "the record index drops out and the copy starts at the table base",
    "copy_dwords_65": "the move copies 65 dwords, leaving the record tail at the incoming bytes",
    "copy_dwords_67": "the move copies 67 dwords, four bytes past the record",
}


def make_case(rng):
    if rng.randrange(14) == 0:
        return {"a": 0, "b": rng.randrange(4), "base_zero": True}
    b = rng.randrange(4)
    a = rng.randrange(0, RECORD_ROWS_LEFT(b))
    return {"a": a, "b": b, "base_zero": False}


FIXED_CASES = [
    {"a": 1, "b": 2, "base_zero": False},           # row 15
    {"a": 0, "b": 0, "base_zero": False},           # row 0
    {"a": 0, "b": 0, "base_zero": True},            # a null base halts on line 0x83
    {"a": 0, "b": 3, "base_zero": False},           # row 21
    {"a": 22, "b": 0, "base_zero": False},          # the last row with a guard row past it
    {"a": 2, "b": 1, "base_zero": False},           # row 9
    {"a": 15, "b": 1, "base_zero": False},          # row 22
    {"a": 3, "b": 2, "base_zero": False},           # row 17
]


def describe(outcome):
    kind, *rest = outcome
    if kind == "halt":
        return f"a halt on line {rest[0]:#x}"
    return f"a copy of table row {rest[0]}"


def run(machine, case):
    """One call; FatalAbort when the halt path runs. Returns the left-behind state."""
    mu = machine.mu
    machine.call(FUNC, case["a"], case["b"], case["out"], limit=LIMIT,
                 regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    return {"eax": mu.reg_read(UC_X86_REG_EAX), "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX), "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI), "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP), "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP)}


def outcome_diff(want, out_got, guard_got):
    """How the landed bytes differ from the expectation; empty when they match."""
    diffs = []
    if want[0] != "copy":
        return diffs
    if out_got != want[2]:
        spot = next((i for i, (x, y) in enumerate(zip(out_got, want[2], strict=True)) if x != y), None)
        diffs.append(f"the out block differs at +{spot:#x}" if spot is not None
                     else "the out block differs in length")
    if guard_got != want[3]:
        diffs.append(f"the {GUARD_SIZE} bytes past out are {guard_got.hex()}, "
                     f"want {want[3].hex()}")
    return diffs


def check_case(machine, case, rig):
    rig.reset()
    scenario(machine, case)
    want = predict(case)
    try:
        got = run(machine, case)
    except FatalAbort:
        got = ("halt", rig.line)
    diffs = []
    if isinstance(got, tuple):
        if got != want:
            diffs.append(f"the run gave {describe(got)}, the model says {describe(want)}")
    elif want[0] == "halt":
        diffs.append(f"the run returned instead of halting on line {ABORT_LINE:#x}")
    else:
        diffs += outcome_diff(want, machine.read(case["out"], RECORD_SIZE),
                              machine.read(case["out"] + RECORD_SIZE, GUARD_SIZE))
        if got["eax"] != case["b"] & 0xFFFFFFFF:
            diffs.append(f"EAX is {got['eax']:#010x}, want the resolution {case['b'] & 0xFFFFFFFF:#x}")
        if got["ecx"] != 0:
            diffs.append(f"ECX came back {got['ecx']:#010x}, want 0")
        if got["edx"] != case["table"]:
            diffs.append(f"EDX came back {got['edx']:#010x}, want the table base {case['table']:#010x}")
        for name, keep in (("ebx", EBX_KEEP), ("esi", ESI_KEEP), ("edi", EDI_KEEP)):
            if got[name] != keep:
                diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {keep:#010x}")
        if got["ebp"] != 0:
            diffs.append(f"EBP came back {got['ebp']:#010x}, want 0")
        if got["esp"] != FINAL_ESP:
            diffs.append(f"ESP came back {got['esp']:#010x}, want {FINAL_ESP:#010x}")
        if got["eip"] != emu.RET_MAGIC:
            diffs.append(f"EIP came back {got['eip']:#010x}, want {emu.RET_MAGIC:#010x}")
    if want[0] == "halt":
        if rig.text != EMPTY_TEXT:
            diffs.append(f"the report text is {rig.text}, want {EMPTY_TEXT:#x}")
        if rig.code != EXIT_CODE:
            diffs.append(f"the exit code is {rig.code:#x}, want {EXIT_CODE:#x}")
        if rig.reported_site != rig.site:
            diffs.append(f"the site passed on is {rig.reported_site:#x}, want {rig.site:#x}")
    for base, image in case["before"]:
        after = machine.read(base, len(image))
        if after != image:
            spot = next(i for i, (a, b) in enumerate(zip(after, image, strict=True)) if a != b)
            diffs.append(f"the block at {base:#010x} changed at +{spot:#x}: "
                         f"{after[spot]:#02x} -> {image[spot]:#02x}")
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def mutated_check(machine, name, case, rig):
    """One bent-expectation run against the real function; None when it matches."""
    rig.reset()
    scenario(machine, case)
    bent = mutated_predict(name, case)
    try:
        got = run(machine, case)
    except FatalAbort:
        got = ("halt", rig.line)
    if isinstance(got, tuple):
        outcome = got
    else:
        outcome = ("copy", stock_row(case), machine.read(case["out"], RECORD_SIZE),
                   machine.read(case["out"] + RECORD_SIZE, GUARD_SIZE))
    if outcome == bent:
        return None
    problem = ("; ".join(outcome_diff(bent, outcome[2], outcome[3]))
               if outcome[0] == "copy" else "")
    return (f"the real run gave {describe(outcome)}, the bent model says "
            f"{describe(bent)}" + (f"; {problem}" if problem else ""))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    rig = Rig(machine)
    for index, case in enumerate(cases):
        try:
            check_case(machine, case, rig)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} belt_record_copy")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case, rig)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()