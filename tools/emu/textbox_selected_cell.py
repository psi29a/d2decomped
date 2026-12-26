#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fbb30 (textbox_selected_cell) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python textbox_selected_cell.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fbb30

FUN_004fbb30 takes the text box in ECX (90 bytes, 0x4fbb30..0x4fbb89).
frontend-text-box.md: the selected line's first cell; 0 with no selection or
when +0x5c bit 0 is clear. Measured body:

1. A null box logs through FUN_00408090/FUN_00408a60 (line 0x2a6) and exits
   through FUN_00681e09 with -1; a box whose first dword is not the magic 4
   does the same with line 0x2a7.
2. A selection of -1 at +0x60, a clear +0x5c bit 0 or no first line at
   +0x48 answer 0. Otherwise it walks from the first line following each
   node's +0x1c; reaching the selection answers that node's word at +0 (its
   first cell), running out of lines answers 0.

## The oracle

Each case plants a box block and a chain of line nodes with their own cells,
then calls; the observations are the recorded error-path calls, whether
execution ended in the exit hook and EAX. Mutants `flags_bit_ignored`,
`walk_starts_at_one`, `first_line_offset_plus_four`, `next_offset_is_twenty`,
`selection_minus_one_returns_first` and `magic_value_is_five` plant model
faults; each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4FBB30
NAME = "textbox_selected_cell"
ADDRESS_CALL = 0x408090          # the log's first half, hands back its CALL site
REPORT = 0x408A60                # the diagnostic itself
FATAL_EXIT = 0x681E09            # exit(-1), which the real code does not pass
TEXT = 0x6CC837                  # the empty file name the fatal logs carry
SITE = 0x4FBB3E                  # the address FUN_00408090 hands back here
MAGIC = 4                        # a box's first dword
LINE_NULL_BOX = 0x2A6            # the null-box fatal's line
LINE_BAD_MAGIC = 0x2A7           # the bad-magic fatal's line
SEL_OFF = 0x60                   # the selected line
FLAGS_OFF = 0x5C                 # bit 0: lines can be selected
FIRST_OFF = 0x48                 # the first line
NEXT_OFF = 0x1C                  # a line's next
CELL_OFF = 0                     # a line's first cell
BOX_WORDS = 0x80
NODE_WORDS = 0x40
MAX_LINES = 4                    # the longest chain a case plants
LIMIT = 20000
STOCK = ("85 c9" "75 1f" "68 a6 02 00 00" "e8 52 c5 f0 ff" "50"
         "68 37 c8 6c 00" "e8 17 cf f0 ff" "83 c4 0c" "6a ff"
         "e8 b6 62 18 00" "83 39 04" "74 07" "68 a7 02 00 00" "eb da"
         "8b 51 60" "83 fa ff" "74 1d" "f6 41 5c 01" "74 17" "8b 41 48"
         "33 c9" "85 c0" "74 0e" "3b d1" "74 0d" "8b 40 1c" "83 c1 01"
         "85 c0" "75 f2" "33 c0" "c3" "8b 00" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


class Rig:
    """One emulator with the three error-path callees hooked and planted lines."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.box = machine.alloc(BOX_WORDS)
        self.lines = [machine.alloc(NODE_WORDS) for _ in range(MAX_LINES)]
        self.calls = []

        def on_address(current):
            site = current.r32(current.mu.reg_read(UC_X86_REG_ESP))
            self.calls.append(("address", (site,)))
            return site

        def on_report(current):
            self.calls.append(("report", tuple(current.arg(index) for index in range(3))))
            return 0

        def on_exit(current):
            self.calls.append(("exit", (current.arg(0),)))
            raise Fatal()

        machine.hook(ADDRESS_CALL, on_address, 0)
        machine.hook(REPORT, on_report, 0)
        machine.hook(FATAL_EXIT, on_exit, 0)

    def run(self, case):
        (magic, flags, selection, cells) = case
        machine = self.machine
        self.calls = []
        chain = tuple(self.lines[:len(cells)]) if cells else ()
        for index, node in enumerate(self.lines):
            cell = cells[index] if index < len(cells) else 0xE0E0_0000 + index
            nxt = chain[index + 1] if index + 1 < len(chain) else 0
            decoy = 0 if not chain or index + 1 >= len(chain) else chain[index + 1] ^ 0x24
            machine.w32(node + CELL_OFF, cell)
            machine.w32(node + NEXT_OFF, nxt)
            machine.w32(node + NEXT_OFF + 4, decoy)
        box = 0 if magic is None else self.box
        machine.w32(self.box + SEL_OFF, selection & 0xFFFFFFFF)
        machine.w32(self.box + FLAGS_OFF, flags & 0xFFFFFFFF)
        machine.w32(self.box + FIRST_OFF, chain[0] if chain else 0)
        machine.w32(self.box + FIRST_OFF + 4, chain[-1] if chain else 0)
        if box:
            machine.w32(box, magic & 0xFFFFFFFF)
        ended = "return"
        try:
            machine.call(ADDR, ecx=box, limit=LIMIT)
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "eax": machine.mu.reg_read(UC_X86_REG_EAX)}


def model(rig, case, mutation=None):
    """What FUN_004fbb30 should answer: the selected line's first cell, or 0."""
    (magic, flags, selection, cells) = case

    def zero():
        return {"calls": (), "ended": "return", "eax": 0}

    if magic is None or (magic != MAGIC and mutation != "magic_value_is_five"):
        word = LINE_BAD_MAGIC if magic is not None else LINE_NULL_BOX
        return {"calls": (("address", (SITE,)), ("report", (TEXT, SITE, word)),
                          ("exit", (0xFFFFFFFF,))), "ended": "exit", "eax": 0}
    selected = selection != -1 or mutation == "selection_minus_one_returns_first"
    selectable = bool(flags & 1) or mutation == "flags_bit_ignored"
    if not selected or not selectable or not cells:
        return zero()
    if mutation == "selection_minus_one_returns_first" and selection == -1:
        return {"calls": (), "ended": "return", "eax": cells[0] & 0xFFFFFFFF}
    if mutation == "walk_starts_at_one":
        index = s32(selection) - 1
    elif mutation == "first_line_offset_plus_four":
        # The +0x4c slot holds the chain's last node; only selection 0 meets it.
        return ({"calls": (), "ended": "return", "eax": cells[-1] & 0xFFFFFFFF}
                if s32(selection) == 0 else zero())
    elif mutation == "next_offset_is_twenty" and s32(selection) >= 1:
        # The word at +0x20 after a node is not the next line there.
        return zero()
    else:
        index = s32(selection)
    if 0 <= index < len(cells):
        return {"calls": (), "ended": "return", "eax": cells[index] & 0xFFFFFFFF}
    return zero()


def fixed_cases():
    """(magic, flags bit 0, the selection, each line's first cell)."""
    return [
        (None, 1, 0, (0xF00D_0001,)),                       # a null box: fatal 0x2a6
        (9, 1, 0, (0xF00D_0002,)),                          # a wrong magic: fatal 0x2a7
        (5, 1, 1, (0xF00D_0013, 0xF00D_0014)),              # magic 5 is still no magic
        (MAGIC, 1, -1, (0xF00D_0003, 0xF00D_0004)),         # no selection answers 0
        (MAGIC, 0, 1, (0xF00D_0005, 0xF00D_0006)),          # lines not selectable: 0
        (MAGIC, 1, 0, (0xF00D_0007,)),                      # the only line's first cell
        (MAGIC, 1, 1, (0xF00D_0008, 0xF00D_0009)),          # the second of two lines
        (MAGIC, 1, 0, (0xF00D_0011, 0xF00D_0012)),          # the head slot's decoy case
        (MAGIC, 1, 2, (0xF00D_000A, 0xF00D_000B)),          # past the last: 0
    ]


def random_case(rng):
    magic = rng.choice((None, MAGIC, MAGIC, 9, 5))
    flags = rng.choice((0, 1, 2, 3))
    selection = rng.choice((-1, -2, 0, 1, 2, 3, rng.getrandbits(8)))
    cells = tuple(0xF00D_0000 + rng.getrandbits(16) for _ in range(rng.choice((0, 1, 2, MAX_LINES))))
    return (magic, flags, selection, cells)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("calls", "ended", "eax"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("flags_bit_ignored", "walk_starts_at_one", "first_line_offset_plus_four",
             "next_offset_is_twenty", "selection_minus_one_returns_first",
             "magic_value_is_five")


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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()