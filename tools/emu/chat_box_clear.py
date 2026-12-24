# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's chat box clear, FUN_0047bdc0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u chat_box_clear.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0047bdc0

FUN_0047bdc0 (`chat_box_clear`) takes no argument and returns with a plain `RET`: it
memsets the chat box's UTF-16 text at 0x7bb638 (0x202 bytes, chat-commands.md:24) with
the CRT memset at 0x681ef0, then stores 0 in the box's character count at 0x7bb5e8 and
in the word at 0x7bb5ec that gates whether the box takes characters. chat-commands.md:26
reads it as the clear `FUN_00455f20` runs when it turns UI 5 on.

The three globals live in game.exe's own data, so the oracle writes junk over the box
and the two words, calls the real function and checks the span byte by byte, with a
guard past the end of the box so a clear that runs long shows up.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x47BDC0
BOX = 0x7BB638
BOX_SIZE = 0x202
COUNT = 0x7BB5E8
OPEN = 0x7BB5EC
GUARD = 0x16
SPAN = (0x7BB5E0, 0x7BB850)


class CaseFailure(Exception):
    pass


class Case:
    """One run: junk over the box and the guard, and the two words' starting values."""

    def __init__(self, rng):
        self.junk = bytes(rng.randrange(1, 256) for _ in range(BOX_SIZE))
        self.tail = bytes(rng.randrange(1, 256) for _ in range(GUARD))
        self.count = rng.randrange(1, 0x100)
        self.open = rng.randrange(1, 4)


def model(case, claim=None):
    """The bytes that should read as zero, the fill value and the two words."""
    first, last, value = 0, BOX_SIZE, 0
    if claim == "length_short":                      # the clear would stop two units early
        last = BOX_SIZE - 2
    elif claim == "length_long":                     # the clear would run past the box
        last = BOX_SIZE + 2
    elif claim == "value_one":                       # the fill byte would be 1
        value = 1
    elif claim == "buffer_shifted":                  # the clear would start four bytes in
        first, last = 4, BOX_SIZE + 4
    elif claim == "memset_skipped":                  # the box would keep its text
        first = last
    count = case.count if claim == "count_kept" else 0
    gate = case.open if claim == "open_kept" else 0
    return first, last, value, count, gate


def describe(case):
    return f"count {case.count} gate {case.open} box {BOX:#x}..{BOX + BOX_SIZE:#x}"


def verify(machine, case, claim=None, saved=None):
    """Junk the span, run the real call, then compare with the model."""
    machine.mu.mem_write(BOX, case.junk)
    machine.mu.mem_write(BOX + BOX_SIZE, case.tail)
    machine.w32(COUNT, case.count)
    machine.w32(OPEN, case.open)
    machine.call(ADDR)
    first, last, value, count, gate = model(case, claim)
    text = machine.read(BOX, BOX_SIZE)
    words = (machine.r32(COUNT), machine.r32(OPEN))
    tail = machine.read(BOX + BOX_SIZE, GUARD)
    machine.mu.mem_write(SPAN[0], saved)

    for i in range(BOX_SIZE):
        want = value if first <= i < last else case.junk[i]
        if text[i] != want:
            raise CaseFailure(f"{describe(case)}: box byte {i:#x} is {text[i]:#x}, "
                              f"model wants {want:#x}")
    if words[0] != count:
        raise CaseFailure(f"{describe(case)}: the count is {words[0]:#x}, model wants {count:#x}")
    if words[1] != gate:
        raise CaseFailure(f"{describe(case)}: the gate is {words[1]:#x}, model wants {gate:#x}")
    for i in range(GUARD):
        want = value if 0 <= i < last - BOX_SIZE else case.tail[i]
        if tail[i] != want:
            raise CaseFailure(f"{describe(case)}: guard byte {i:#x} past the box is "
                              f"{tail[i]:#x}, model wants {want:#x}")
    return text


CLAIMS = (
    "length_short",
    "length_long",
    "value_one",
    "buffer_shifted",
    "memset_skipped",
    "count_kept",
    "open_kept",
)


def main():
    parser = argparse.ArgumentParser(description="the chat box clear")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    saved = machine.read(SPAN[0], SPAN[1] - SPAN[0])
    rng = random.Random(args.seed)

    made = 0
    while made < args.count:
        case = Case(rng)
        try:
            verify(machine, case, saved=saved)
        except CaseFailure as err:
            raise SystemExit(
                f"case failed (seed {args.seed}, case {made}, --count {made + 1}): {err}"
            ) from None
        made += 1
    print(f"ok: {made} cases for FUN_0047bdc0 chat_box_clear")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            note = ""
            for probe in range(40):
                case = Case(random.Random(args.seed + probe))
                try:
                    verify(machine, case, claim, saved=saved)
                except CaseFailure as err:
                    caught = True
                    note = str(err)
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0047bdc0.{claim} — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()