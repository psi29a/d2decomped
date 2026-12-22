# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0065c180 (inventory_rect) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python inventory_rect.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0065c180

FUN_0065c180 copies the first four dwords of one row of the inventory
rectangle table. Three stack words — the row number in [EBP+8], the mode in
[EBP+0xc] and the destination in [EBP+0x10] — ending on `RET 0xc`. XrefsTo
(2026-12-22) lists ten call sites, all of them inside FUN_004835b0: each
pushes a destination, then [0x7a5218], then a small row number.

The body takes the mode from [EBP+0xc], shifts it left by four and adds
[EBP+8], so the index is row + mode x 16. It loads the table base out of
DAT_0x96d4f4, which inventory_txt_load (FUN_0065b660) writes, and halts on
assert line 0x7f when that base is 0; the index is then compared unsigned with
DAT_0x96d4f0, the row count that loader insists on being 0x20, and line 0x8c
reports an index above it — an index equal to the count passes. The source is
base + index x 0xf0, and a further line-0x8c halt reports that sum when it is
0 although the base is not. Four MOV pairs write the dwords to the destination
word. EAX leaves with the last dword copied, ECX with the destination and EDX
with the third one; EBX, ESI and EDI are untouched.

All three halts run one block: FUN_00408090 hands back its call site (0x65c19d
from both of them), that word and DAT_006cc837 go to FUN_00408a60, ADD ESP
clears the three words and -1 goes to FUN_00681e09. This oracle hooks all four;
the first reads the word its CALL left, as those four bytes do. Each bend of
`--mutation-check` moves one decision of the body:
`null_base_reports_line_0x8c`, `range_checked_before_base`, `range_is_closed`,
`no_range_check`, `index_ignores_the_mode`, `the_sixteen_lands_on_n`,
`row_stride_skipped`, `zero_row_test_uses_the_index`,
`head_starts_one_rectangle_later`, `head_dwords_reverse_order`,
`third_dword_only`, `five_dwords_move`, `destination_is_the_table_base` and
`base_comes_from_the_decoy_word`.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x65C180
TABLE_BASE_GLOBAL = 0x96D4F4       # the base inventory_txt_load stores
ROW_COUNT_GLOBAL = 0x96D4F0        # its row count, 0x20 after a load
LINE_SITE = 0x408090               # assert line in, site dword out
REPORT = 0x408A60                  # (text, site, line) reporter
EXIT = 0x681E09                    # exit(code)
EMPTY_TEXT = 0x6CC837
SITE_RETURN = 0x65C19D             # the word FUN_00408090 hands back from both blocks
NULL_BASE_LINE = 0x7F
RANGE_LINE = 0x8C
EXIT_CODE = 0xFFFFFFFF         # the word `PUSH -1` leaves on the stack
M32 = 0xFFFFFFFF
SIXTEEN = 16
ROW_SIZE = 0xF0
HEAD_DWORDS = 4
ROWS = 128                         # the table this oracle plants; game.exe loads 32
OUT_WINDOW = 32                    # the four copied dwords plus a guard past them
OUT_FILL = 0x9E
GUARD_FILL = 0xC7
TABLE_WINDOW = 32                  # row 0 of the base, which a bent destination would hit
LIMIT = 400
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (HEAD_DWORDS + 1)
FINAL_ESP = ENTRY_ESP + 4 * (HEAD_DWORDS + 1)
KEEP = {"ebx": 0xEB3EB3EB, "esi": 0xE51E51E5, "edi": 0xED1ED1ED}


class FatalExit(Exception):
    """The exit call ran: a halt path was taken."""


DECOY_SALT = 0x40


def table_bytes(offset, size, salt=0):
    """The planted pattern at a byte offset from a table's base; every dword distinct."""
    out = bytearray(size)
    for step in range(size):
        position = offset + step
        out[step] = (position // ROW_SIZE * 13 + position % ROW_SIZE * 7 + salt) & 0xFF
    return bytes(out)


def plant_table(machine):
    """Two tables of ROWS rows each: the base a case plants, and a decoy one."""
    main = machine.alloc(ROWS * ROW_SIZE)
    decoy = machine.alloc(ROWS * ROW_SIZE)
    machine.mu.mem_write(main, table_bytes(0, ROWS * ROW_SIZE))
    machine.mu.mem_write(decoy, table_bytes(0, ROWS * ROW_SIZE, DECOY_SALT))
    return main, decoy


class Rig:
    """Hooks the three callees of a halt; records their arguments and registers."""

    def __init__(self, machine):
        self.calls = []
        self.exit_registers = {}
        machine.hook(LINE_SITE, self.on_site, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 0)

    def reset(self):
        self.calls = []
        self.exit_registers = {}

    def on_site(self, machine):
        """FUN_00408090: the address its own CALL left."""
        site = machine.r32(machine.mu.reg_read(x86_const.UC_X86_REG_ESP))
        self.calls.append(("address", (site,)))
        return site

    def on_report(self, machine):
        """FUN_00408a60: the text, the site passed on and the line."""
        self.calls.append(("report", tuple(machine.arg(index) for index in range(3))))
        return 0

    def on_exit(self, machine):
        """FUN_00681e09: the code; where execution stops."""
        self.exit_registers = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
        self.calls.append(("exit", (machine.arg(0),)))
        raise FatalExit()


REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp", "eip")}


def expected_of(case, bend=None):
    """What game.exe does with this case; `bend` moves one decision of the body."""
    base = case["decoy"] if bend == "base_comes_from_the_decoy_word" else case["base"]
    index = (case["row"] + SIXTEEN * case["mode"]) & M32
    if bend == "index_ignores_the_mode":
        index = case["row"] & M32
    elif bend == "the_sixteen_lands_on_n":
        index = (SIXTEEN * case["row"] + case["mode"]) & M32

    null_line = RANGE_LINE if bend == "null_base_reports_line_0x8c" else NULL_BASE_LINE

    def halt(line, ecx):
        calls = (("address", (SITE_RETURN,)), ("report", (EMPTY_TEXT, SITE_RETURN, line)),
                 ("exit", (EXIT_CODE,)))
        return {"halt": True, "calls": calls, "ecx": ecx & M32}

    above = index >= case["count"] if bend == "range_is_closed" else index > case["count"]
    if bend == "range_checked_before_base":
        if above:
            return halt(RANGE_LINE, base)
        if base == 0:
            return halt(null_line, 0)
    else:
        if base == 0:
            return halt(null_line, 0)
        if bend != "no_range_check" and above:
            return halt(RANGE_LINE, base)

    offset = index if bend == "row_stride_skipped" else index * ROW_SIZE
    if bend == "zero_row_test_uses_the_index":
        if index == 0:
            return halt(RANGE_LINE, base)
    elif (offset + base) & M32 == 0:
        return halt(RANGE_LINE, base)

    start = offset + (HEAD_DWORDS * 4 if bend == "head_starts_one_rectangle_later" else 0)
    words = (5 if bend == "five_dwords_move" else HEAD_DWORDS) - (1 if bend == "third_dword_only" else 0)
    source = table_bytes(start, words * 4, DECOY_SALT if base == case["decoy"] else 0)
    dwords = list(struct.unpack(f"<{words}I", source))
    if bend == "head_dwords_reverse_order":
        dwords.reverse()

    payload = b"".join(struct.pack("<I", word) for word in dwords)
    to_base = bend == "destination_is_the_table_base"
    out_window = bytearray([OUT_FILL] * HEAD_DWORDS * 4 + [GUARD_FILL] * (OUT_WINDOW - HEAD_DWORDS * 4))
    out_window[:len(payload)] = payload
    table_image = b""
    if case["watched"]:
        image = bytearray(table_bytes(0, TABLE_WINDOW, DECOY_SALT if base == case["decoy"] else 0))
        if to_base:
            image[:len(payload)] = payload
        table_image = bytes(image)

    return {"halt": False, "out": bytes(out_window), "table": table_image, "index": index,
            "eax": dwords[-1], "ecx": case["base"] if to_base else case["out"],
            "edx": struct.unpack("<I", source[2 * 4:3 * 4])[0]}


MUTATIONS = {
    "null_base_reports_line_0x8c": "a null base reports line 0x8c instead of 0x7f",
    "range_checked_before_base": "the row count is compared before the table base",
    "range_is_closed": "an index equal to the row count halts instead of copying",
    "no_range_check": "the row count is not compared at all",
    "index_ignores_the_mode": "the mode does not enter the row index",
    "the_sixteen_lands_on_n": "the x16 lands on the row number instead of the mode",
    "row_stride_skipped": "the index is added to the base without the 0xf0 stride",
    "zero_row_test_uses_the_index": "the zero test reads the row index rather than the source address",
    "head_starts_one_rectangle_later": "the copy starts one rectangle into the row",
    "head_dwords_reverse_order": "the four dwords land in reverse order",
    "third_dword_only": "three dwords move and the fourth keeps its incoming bytes",
    "five_dwords_move": "five dwords move, four past the head",
    "destination_is_the_table_base": "the copy writes at the table base instead of the destination word",
    "base_comes_from_the_decoy_word": "the source table comes from another global than DAT_0x96d4f4",
}


def make_case(rng):
    """A random case: readable rows, once in twelve a halt or a tight count."""
    if rng.randrange(12) == 0:
        return new_case(row=rng.randrange(4), mode=rng.randrange(2), base_kind="null")
    mode = rng.randrange(4)
    row = rng.randrange(max(1, ROWS - SIXTEEN * mode))
    count = rng.choice((ROWS, 32, 6)) if rng.randrange(3) == 0 else row + SIXTEEN * mode + rng.randrange(3)
    return new_case(row=row, mode=mode, base_kind="table", count=count)


def new_case(row, mode, base_kind="table", count=ROWS):
    """A case's inputs; its destination and planted base come from `scenario`."""
    return {"row": row, "mode": mode, "count": count, "base_kind": base_kind}


FIXED_CASES = [
    new_case(row=6, mode=0),                                   # a site-shaped call, index 6
    new_case(row=6, mode=1),                                   # index 22
    new_case(row=0, mode=0),                                   # row 0, which the zero test passes
    new_case(row=6, mode=0, count=6),                           # an index equal to the count
    new_case(row=7, mode=0, count=6),                          # an index above the count
    new_case(row=1, mode=0, base_kind="null"),                 # a null base, line 0x7f
    new_case(row=9, mode=0, count=6, base_kind="null"),        # both halts apply; the base wins
    new_case(row=5, mode=0, base_kind="wrap"),                 # a source address that wraps to 0
    new_case(row=4, mode=1, base_kind="decoy"),                # the second table as the base
]


def scenario(machine, case, tables):
    """Plant both globals and a filled destination window."""
    table, decoy = tables
    case["table"], case["decoy"] = table, decoy
    if case["base_kind"] == "null":
        case["base"] = 0
        case["watched"] = False
    elif case["base_kind"] == "wrap":
        case["base"] = (M32 + 1 - case["row"] * ROW_SIZE) & M32   # index x 0xf0 lands on 0
        case["watched"] = False
    else:
        case["base"] = decoy if case["base_kind"] == "decoy" else table
        case["watched"] = True
    machine.w32(TABLE_BASE_GLOBAL, case["base"])
    machine.w32(ROW_COUNT_GLOBAL, case["count"])
    block = machine.alloc(OUT_WINDOW)
    machine.mu.mem_write(block, bytes([OUT_FILL]) * 16 + bytes([GUARD_FILL]) * (OUT_WINDOW - 16))
    case["out"] = block


def run(machine, case):
    """One call. Returns the left-behind registers; raises FatalExit on a halt."""
    machine.call(FUNC, case["row"], case["mode"], case["out"], limit=LIMIT, regs=dict(KEEP))
    return {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}


def describe(want):
    if want["halt"]:
        return f"a halt on line {want['calls'][1][1][2]:#x}"
    return f"a copy out of index {want['index']}"


def first_diff(got, want):
    spot = next((i for i, (a, b) in enumerate(zip(got, want, strict=True)) if a != b), None)
    return "in length" if spot is None else f"at +{spot:#x}"


def compare(want, case, machine, rig, got):
    """Every observable that differs from the model."""
    diffs = []
    if want["halt"]:
        if not isinstance(got, tuple):
            return ["the run returned instead of halting"]
        if list(rig.calls) != [tuple(call) for call in want["calls"]]:
            diffs.append(f"the callees were {rig.calls}, want {[tuple(c) for c in want['calls']]}")
        ecx = rig.exit_registers.get("ecx")
        if ecx != want["ecx"]:
            diffs.append(f"ECX at the exit is {ecx:#x} when the model says {want['ecx']:#x}")
        for name, keep in KEEP.items():
            value = rig.exit_registers.get(name)
            if value != keep:
                diffs.append(f"{name.upper()} at the exit is {value:#x}, want {keep:#x}")
        return diffs
    if isinstance(got, tuple):
        return [f"the run halted on line {rig.calls[1][1][2]:#x}, the model says {describe(want)}"]
    out = machine.read(case["out"], OUT_WINDOW)
    if out != want["out"]:
        diffs.append(f"the window at the destination differs {first_diff(out, want['out'])}: {out.hex()}")
    if case["watched"]:
        table = machine.read(case["base"], TABLE_WINDOW)
        if table != want["table"]:
            diffs.append(f"the window at the table base differs {first_diff(table, want['table'])}")
    for name in ("eax", "ecx", "edx"):
        if got[name] != want[name]:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {want[name]:#010x}")
    for name, keep in KEEP.items():
        if got[name] != keep:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {keep:#010x}")
    for name, value in (("ebp", 0), ("esp", FINAL_ESP), ("eip", emu.RET_MAGIC)):
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    return diffs


class Runner:
    """One machine with its two planted tables and its hooked callees."""

    def __init__(self, machine):
        self.machine = machine
        self.tables = plant_table(machine)
        self.rig = Rig(machine)

    def attempt(self, case):
        """Run one case; the registers, or a marker for the halt path."""
        self.rig.reset()
        scenario(self.machine, case, self.tables)
        try:
            return run(self.machine, case)
        except FatalExit:
            return ("halt",)


def check_case(runner, case):
    """One real run against the model; `scenario` plants the pointers it reads."""
    got = runner.attempt(case)
    want = expected_of(case)
    diffs = compare(want, case, runner.machine, runner.rig, got)
    if diffs:
        raise SystemExit(f"{describe(want)}: {'; '.join(diffs)}")


def mutated_check(runner, name, case):
    """One bent expectation against the real function; None when it matches."""
    got = runner.attempt(case)
    want = expected_of(case, name)
    diffs = compare(want, case, runner.machine, runner.rig, got)
    return "; ".join(diffs) if diffs else None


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

    runner = Runner(emu.Emu(str(exe)))
    cases = [dict(case) for case in FIXED_CASES]
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(runner, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} inventory_rect ({len(FIXED_CASES)} of them fixed)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(runner, name, dict(case))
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