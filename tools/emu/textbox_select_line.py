#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fb9d0 (textbox_select_line) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python textbox_select_line.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fb9d0

FUN_004fb9d0 takes the text box in ECX and a line in EDX (89 bytes,
0x4fb9d0..0x4fba28). frontend-text-box.md: it sets the selected line, a
negative one giving -1 and one at or past the last giving the last (-1 for
an empty list). Measured body:

1. A null box logs through FUN_00408090/FUN_00408a60 (line 0x262) and exits
   through FUN_00681e09 with -1; a box whose first dword is not the magic 4
   does the same with line 0x263.
2. Otherwise the selection stored at +0x60 clamps the line between -1 and
   the line count at +0x54 less one: the line as given while it is in
   range, -1 for any negative one, and the last row (or -1 on an empty
   list) for one at or past it.

## The oracle

Each case plants a box block with its magic, count and a marker selection,
then calls; the observations are the recorded error-path calls, whether
execution ended in the exit hook, and the selection cell afterwards.
Mutants `negative_line_stored`, `past_last_not_clamped`,
`empty_list_selects_zero`, `magic_check_skipped`, `null_path_line_off` and
`clamped_to_count` plant model faults; each is caught at the default count
and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4FB9D0
NAME = "textbox_select_line"
ADDRESS_CALL = 0x408090          # the log's first half, hands back its CALL site
REPORT = 0x408A60                # the diagnostic itself
FATAL_EXIT = 0x681E09            # exit(-1), which the real code does not pass
TEXT = 0x6CC837                  # the empty file name the fatal logs carry
SITE = 0x4FB9DE                  # the address FUN_00408090 hands back here
MAGIC = 4                        # a box's first dword
LINE_NULL_BOX = 0x262            # the null-box fatal's line
LINE_BAD_MAGIC = 0x263           # the bad-magic fatal's line
COUNT_OFF = 0x54                 # the line count
SEL_OFF = 0x60                   # the selected line
SEL_MARKER = 0xAAAAAAAA          # what +0x60 holds before any store shows
BOX_WORDS = 0x80
LIMIT = 20000
STOCK = ("85 c9" "75 1f" "68 62 02 00 00" "e8 b2 c6 f0 ff" "50"
         "68 37 c8 6c 00" "e8 77 d0 f0 ff" "83 c4 0c" "6a ff"
         "e8 16 64 18 00" "83 39 04" "74 07" "68 63 02 00 00" "eb da"
         "83 fa ff" "56" "7e 04" "8b f2" "eb 03" "83 ce ff" "8b 41 54"
         "83 c0 ff" "3b f0" "5e" "7d 0e" "83 fa ff" "7e 06" "8b c2"
         "89 41 60" "c3" "83 c8 ff" "89 41 60" "c3")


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
    """One emulator with the three error-path callees hooked and a planted box."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.box = machine.alloc(BOX_WORDS)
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
        (magic, count, line) = case
        machine = self.machine
        self.calls = []
        machine.w32(self.box + COUNT_OFF, count & 0xFFFFFFFF)
        machine.w32(self.box + SEL_OFF, SEL_MARKER)
        box = 0 if magic is None else self.box
        if box:
            machine.w32(box, magic & 0xFFFFFFFF)
        ended = "return"
        try:
            machine.call(ADDR, ecx=box, edx=line & 0xFFFFFFFF, limit=LIMIT)
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "sel": machine.r32(self.box + SEL_OFF)}


def selected(count, line, mutation):
    """The word stored at +0x60, per the body's three-way clamp."""
    if mutation == "empty_list_selects_zero" and count == 0:
        return 0
    last = s32(count - 1 + (1 if mutation == "clamped_to_count" else 0))
    normalised = line if line > -1 else -1
    if normalised >= last:
        return line if mutation == "past_last_not_clamped" and line > -1 else last
    if line <= -1:
        return line if mutation == "negative_line_stored" else -1
    return line


def model(rig, case, mutation=None):
    """What FUN_004fb9d0 should do: the fatal logs, or the clamped selection."""
    (magic, count, line) = case
    fatal = magic is None or (magic != MAGIC and mutation != "magic_check_skipped")
    if fatal:
        word = LINE_BAD_MAGIC if magic is not None else \
            (LINE_NULL_BOX - 1 if mutation == "null_path_line_off" else LINE_NULL_BOX)
        calls = (("address", (SITE,)), ("report", (TEXT, SITE, word)),
                 ("exit", (0xFFFFFFFF,)))
        return {"calls": calls, "ended": "exit", "sel": SEL_MARKER}
    return {"calls": (), "ended": "return", "sel": selected(count, line, mutation) & 0xFFFFFFFF}


def fixed_cases():
    """(magic, line count, the requested line): every shape and both fatals."""
    return [
        (None, 3, 1),                                       # a null box: fatal 0x262
        (7, 3, 1),                                          # a wrong magic: fatal 0x263
        (MAGIC, 0, 5),                                      # an empty list: -1 whatever
        (MAGIC, 0, -3),                                     # a negative line on none at all
        (MAGIC, 3, -3),                                     # a negative line among three rows
        (MAGIC, 3, 7),                                      # past the last: the last row
        (MAGIC, 3, 1),                                      # in range: the line itself
        (MAGIC, 1, 0),                                      # a one-line list keeps its only row
    ]


def random_case(rng):
    magic = rng.choice((None, MAGIC, MAGIC, 7, 0xFFFFFFFF))
    count = rng.choice((0, 1, 2, 3, rng.getrandbits(4) % 6))
    line = rng.choice((-5, -1, 0, 1, rng.getrandbits(8), rng.getrandbits(32)))
    return (magic, count, s32(line))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("calls", "ended", "sel"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("negative_line_stored", "past_last_not_clamped", "empty_list_selects_zero",
             "magic_check_skipped", "null_path_line_off", "clamped_to_count")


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