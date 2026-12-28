# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00660d10 (belt_box_rect) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python belt_box_rect.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00660d10

FUN_00660d10 copies one box rectangle out of the belts table. Four stack words — the belt row, the
resolution, the destination and the box number — and `RET 0x10`. It forms the row `belt + resolution x 7`
(the stride `belt_record_copy` uses on this same table), scales it by 0x108 onto the base at
DAT_0096d4f8, then takes that record's byte at `box x 16 + 8` and moves four dwords from there to the
destination.

Three asserts stand on that path, all through one reporter: line 0x79 when the table base is 0, line 0x7a
when `base + row x 0x108` comes out 0 — which only a row big enough to wrap the word can do — and line
0x8f when that record plus `box x 16 + 8` is itself 0. Each pushes its line to FUN_00408090, which
answers with the address of the call after it (runtime-support.md), hands that answer and the file word at
0x6cc837 to FUN_00408a60, and then leaves through FUN_00681e09, which does not come back.

Nothing else is read: no bound on either index, none on the box number. The dwords go over one at a
time, so ECX ends up holding the destination and EAX and EDX its last word; EBX, ESI, EDI and EBP are
whatever they were given, and that stack word goes with the return.

Six call sites in three functions reach it (`XrefsTo`, 2026-12-22), among them `FUN_004978d0` at
0x4978f5, which passes `[0x722354]`, the address of a local, `DAT_007a5218` and its own first word — the
belt row and resolution pair the two belt UI functions use. unnamed-frontier.md:506 carries the row.

The oracle scripts that global and a real table of rows, plants the destination with a fill so a
rectangle that never lands shows, and leaves FUN_00408090 as game.exe wrote it, so the address those
reports carry is measured rather than assumed. Seven fixed cases cover a copy from the middle of a table,
one from the first record, a null table base, a row whose product wraps to 0, a rectangle that wraps to
0, one many rows down the table and a box near the end of a record; random cases re-roll them.
Twelve bends of `--mutation-check` each move one decision:
`the_belt_and_the_resolution_change_places`, `the_row_size_is_another_number`,
`the_box_rectangle_is_not_scaled`, `the_element_starts_at_the_record_itself`,
`a_null_table_base_copies_anyway`, `the_first_assert_reports_another_line`,
`the_second_assert_reports_another_line`, `the_third_assert_reports_another_line`,
`only_three_dwords_are_copied`, `eax_keeps_the_element_address`,
`the_out_pointer_comes_from_the_resolution` and `esp_comes_back_where_it_was_found`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UcError
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x660D10

WORDS = 4                        # four stack words, and the function's own `RET 0x10` pops them
ROW_SIZE = 0x108                 # one belt record; a rectangle sits at box x 16 + 8 inside it
BOX_STEP = 16                    # how far apart two of those rectangles are
BOX_OFFSET = 8
TABLE_GLOBAL = 0x96D4F8          # the base belts_txt_load stores (belt_record_copy.py)
REPORT = 0x408A60                # (text, site), both words on the stack; its caller pops them
EXIT = 0x681E09                  # which does not come back
EMPTY_TEXT = 0x6CC837            # the file word those reports carry
REPORTED_SITE = 0x660D33         # measured: the address FUN_00408090 answers with from 0x660d2e
TABLE_LINE = 0x79                # a null table base
RECORD_LINE = 0x7A               # a record address that came out 0
BOX_LINE = 0x8F                  # and one for the rectangle itself
OUT_FILL = 0x9E                  # what the destination holds before anything lands in it
ROWS_CAP = 512                   # more rows than this are read from memory rather than planted
LIMIT = 400

BASE_ESP = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = BASE_ESP - 4 * (1 + WORDS)
FINAL_ESP = ENTRY_ESP + 4 + 4 * WORDS        # `RET 0x10` pops the return word and its own four
KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "ecx": 0xC0FFEE00, "edx": 0xD12ED12E,
        "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP, "esp": UC_X86_REG_ESP}


class Fatal(Exception):
    """Raised inside the FUN_00681E09 hook, from which the real code does not come back."""

    def __init__(self, word):
        super().__init__(f"the copy ended inside the fatal exit at {word:#x}")
        self.word = word


def row_bytes(row):
    """One table row: a byte pattern no two rows share."""
    return bytes(((row * 37 + offset * 11) & 0xFF) for offset in range(ROW_SIZE))


def belt_for(table, target):
    """The row index that puts a record at `target`; both wrap cases need one.

    A row step is 0x108 = 8 x 33, so with the base a multiple of 8 there is one answer modulo 2^29.
    """
    return ((((target - table) & 0xFFFFFFFF) // 8) * pow(33, -1, 1 << 29)) % (1 << 29)


class Rig:
    """Hooks the reporter and its exit; FUN_00408090 stays game.exe's, so its answer is measured."""

    def __init__(self, machine):
        self.events = []
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 0)

    def begin(self):
        self.events = []

    def on_report(self, machine):
        """The report itself: the file word, the measured site and the line it was pushed with.

        The line is still on the stack there — FUN_00408090 leaves its word for this `ADD ESP,0xc`.
        """
        self.events.append(("report", (machine.arg(0), machine.arg(1), machine.arg(2))))
        return 0

    def on_exit(self, machine):
        """The fatal exit, from which the real code does not come back."""
        self.events.append(("exit", (machine.arg(0) & 0xFFFFFFFF,)))
        raise Fatal(machine.arg(0))


def plant(machine, case):
    """Script the table global and a destination holding nothing but its fill."""
    out = machine.alloc(ROW_SIZE + 16)
    machine.mu.mem_write(out, bytes([OUT_FILL]) * (ROW_SIZE + 16))
    case["out"] = out
    case["before"] = machine.read(out, 16)
    if case["zero_base"]:
        machine.w32(TABLE_GLOBAL, 0)
        case["table"] = 0
        return

    table = machine.alloc(ROW_SIZE * ROWS_CAP)
    for row in range(ROWS_CAP):
        machine.mu.mem_write(table + row * ROW_SIZE, row_bytes(row))
    machine.w32(TABLE_GLOBAL, table)
    case["table"] = table
    if case["wrap"] == "record":                  # that record's own address comes out 0
        case["belt"] = belt_for(table, 0)
    elif case["wrap"] == "box":                   # and the rectangle inside it does
        case["belt"] = belt_for(table, (-case["box"] * BOX_STEP - BOX_OFFSET) & 0xFFFFFFFF)


def index_of(case):
    """The row this call reads: the belt plus seven per resolution step, in 32-bit arithmetic."""
    belt = case["belt"]
    resolution = case["resolution"]
    if bend_is(case, "the_belt_and_the_resolution_change_places"):
        belt, resolution = resolution, belt
    return (belt + 7 * resolution) & 0xFFFFFFFF


def element_of(case, index):
    """Where game.exe's own arithmetic puts the rectangle: its address or the line it halts on."""
    row_size = 0x3C if bend_is(case, "the_row_size_is_another_number") else ROW_SIZE
    record = (case["table"] + index * row_size) & 0xFFFFFFFF
    if record == 0:
        return None, RECORD_LINE if not bend_is(case, "the_second_assert_reports_another_line") \
            else 0x7B
    step = 1 if bend_is(case, "the_box_rectangle_is_not_scaled") else BOX_STEP
    offset = 0 if bend_is(case, "the_element_starts_at_the_record_itself") else BOX_OFFSET
    element = (record + case["box"] * step + offset) & 0xFFFFFFFF
    return (element, None) if element else (None, BOX_LINE if
                                            not bend_is(case, "the_third_assert_reports_another_line")
                                            else 0x90)


def bend_is(case, name):
    """Whether this run is the bent one that names it."""
    return case["bend"] == name


UNREADABLE = 0xDEAD_BEEF             # a bent element that lands nowhere game.exe has mapped


def words_at(machine, element, count):
    """The dwords the model expects at the address its own arithmetic picked."""
    words = []
    for step in range(count):
        try:
            words.append(int.from_bytes(machine.read(element + step * 4, 4), "little"))
        except UcError:
            words.append(UNREADABLE)
    return words


def expected_of(machine, case):
    """What the call leaves: its reports on a fatal path and the destination otherwise."""
    bend = case["bend"]
    if case["table"] == 0 and bend != "a_null_table_base_copies_anyway":
        return ("halt", 0x83 if bend == "the_first_assert_reports_another_line" else TABLE_LINE)

    element, line = element_of(case, index_of(case))
    if element is None:
        return ("halt", line)

    count = 3 if bend == "only_three_dwords_are_copied" else 4
    words = words_at(machine, element, count)
    if bend == "the_out_pointer_comes_from_the_resolution":
        words = [OUT_FILL] * 4                    # nothing lands in the destination at all
    return ("copy", words, element)


def compare(case, rig, expectation, got):
    """Every observable that differs: its reports and either the destination or the registers."""
    kind = expectation[0]
    if got["fault"] and kind != "halt":
        return [f"the call faults: {got['fault'][:120]}"]

    if kind == "halt":
        if not got["halted"]:
            return ["the call came back rather than ending inside the fatal exit"]
        line = expectation[1]
        want = [("report", (EMPTY_TEXT, REPORTED_SITE, line)), ("exit", (0xFFFFFFFF,))]
        found = [tuple(event) for event in rig.events]
        if found != want:
            shown = "; ".join(f"{label}: {given}" for label, given in found) or "nothing recorded"
            return [f"the fatal path gives {shown}, want line {line:#x} reported at "
                    f"{REPORTED_SITE:#x} then exit 0xffffffff"]
        if case["before"] != got["after"]:
            return [f"the destination moved on a fatal path: {got['after'][:8].hex()}"]
        return []

    if got["halted"]:
        return ["the call ended inside the fatal exit, where a copy was expected"]

    words = expectation[1]
    kept = bytearray(got["after"])
    diffs = []
    for step, word in enumerate(words):
        if kept[step * 4:step * 4 + 4] != word.to_bytes(4, "little"):
            diffs.append(f"destination dword {step} holds {kept[step * 4:step * 4 + 4].hex()}, "
                         f"want {word:#010x}")
    for step in range(len(words), 4):
        if kept[step * 4] != OUT_FILL:
            diffs.append(f"destination dword {step} moved to {kept[step * 4:step * 4 + 4].hex()}")
    # EDX last held the dword read at element + 8, one before the one EAX ends up with.
    third_word = words[2] if len(words) > 2 else words[-1]
    wanted = {"ecx": case["out"], "eax": words[-1], "edx": third_word,
              "ebx": KEEP["ebx"], "esi": KEEP["esi"], "edi": KEEP["edi"], "ebp": KEEP["ebp"],
              "esp": ENTRY_ESP if bend_is(case, "esp_comes_back_where_it_was_found") else FINAL_ESP}
    if bend_is(case, "eax_keeps_the_element_address"):
        wanted["eax"] = expectation[2]
    for name, value in wanted.items():
        if got[name] != value & 0xFFFFFFFF:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value & 0xFFFFFFFF:#010x}")
    return diffs


def run(machine, rig, case):
    """One call; what it reported, the destination afterwards and the registers."""
    try:
        machine.call(FUNC, case["belt"], case["resolution"], case["out"], case["box"], limit=LIMIT,
                     regs={"eax": KEEP["eax"], "ebx": KEEP["ebx"], "esi": KEEP["esi"],
                           "edi": KEEP["edi"], "ebp": KEEP["ebp"]})
    except Fatal:
        return {"halted": True, "after": machine.read(case["out"], 16), "fault": ""}
    except RuntimeError as stop:
        return {"halted": False, "after": b"", "fault": str(stop)}
    got = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
    got.update({"after": machine.read(case["out"], 16), "halted": False, "fault": ""})
    return got


def attempt(machine, rig, spec, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    case = dict(spec)
    case["bend"] = bend or ""
    plant(machine, case)
    rig.begin()
    expectation = expected_of(machine, case)
    got = run(machine, rig, case)
    return compare(case, rig, expectation, got)


def mutated_check(machine, rig, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(machine, rig, spec, bend)
    return "; ".join(diffs) if diffs else None


MUTATIONS = {
    "the_belt_and_the_resolution_change_places": "the belt row and the resolution change places",
    "the_row_size_is_another_number": "a record is not 0x108 bytes",
    "the_box_rectangle_is_not_scaled": "the box number is used as an offset rather than x 16",
    "the_element_starts_at_the_record_itself": "the rectangle starts at the record's own byte 0",
    "a_null_table_base_copies_anyway": "a null table base copies instead of halting on line 0x79",
    "the_first_assert_reports_another_line": "the null-base assert reports line 0x83",
    "the_second_assert_reports_another_line": "the wrapped-record assert reports line 0x7b",
    "the_third_assert_reports_another_line": "the rectangle assert reports line 0x90",
    "only_three_dwords_are_copied": "one dword of the rectangle is left at its incoming bytes",
    "eax_keeps_the_element_address": "EAX comes back holding the rectangle's address",
    "the_out_pointer_comes_from_the_resolution": "nothing lands in the destination at all",
    "esp_comes_back_where_it_was_found": "ESP comes back where it was found rather than past its words",
}


def make_case(rng):
    """A belt, a resolution, a box and whether the table is there at all."""
    return {"belt": rng.randrange(4), "resolution": rng.randrange(12), "box": rng.randrange(6),
            "zero_base": rng.randrange(10) == 0, "wrap": ""}


def fixed_cases():
    """One case per shape worth pinning.

    `belt_for` gives the belt that puts a chosen address where this function reads it: one whose own row
    product comes out 0 answers line 0x7a, and one whose rectangle does answers line 0x8f. Neither is
    reachable any other way, so both are pinned here rather than left to random cases.
    """
    return [
        {"belt": 1, "resolution": 2, "box": 3, "zero_base": False, "wrap": ""},
        {"belt": 0, "resolution": 0, "box": 0, "zero_base": False, "wrap": ""},
        {"belt": 3, "resolution": 5, "box": 7, "zero_base": True, "wrap": ""},
        {"belt": 0, "resolution": 0, "box": 0, "zero_base": False, "wrap": "record"},
        {"belt": 0, "resolution": 0, "box": 1, "zero_base": False, "wrap": "box"},
        {"belt": 3, "resolution": 62, "box": 2, "zero_base": False, "wrap": ""},
        {"belt": 2, "resolution": 1, "box": 9, "zero_base": False, "wrap": ""},
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    fixed = fixed_cases()
    specs = list(fixed)
    rng = random.Random(args.seed)
    while len(specs) < args.count:
        specs.append(make_case(rng))

    for index, spec in enumerate(specs):
        try:
            diffs = attempt(machine, rig, spec)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(specs)} cases for FUN_{FUNC:08x} belt_box_rect ({len(fixed)} of them fixed)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, spec in enumerate(specs[:len(fixed)]):
            problem = mutated_check(machine, rig, spec, name)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at[:200]}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()