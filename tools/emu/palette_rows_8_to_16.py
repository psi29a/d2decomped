# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006b1dc0 (palette_rows_8_to_16) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python palette_rows_8_to_16.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b1dc0

FUN_006b1dc0 takes ECX the source bytes, EDX the destination, then four stack
words cleaned by RET 0x10 — video-drivers.md:505 gives its shape: width, rows
and the destination pitch in pixels, plus a fourth word no path reads. The
callers are the sprite texture upload (d3d_sprite_texture FUN_006b5d40 at
0x6b6107, names.tsv) and the subtile bind FUN_006bba00 at 0x6bbae5. It expands
8-bit palette indices to 16-bit colours through the word table at 0x96fa80 —
built at runtime by the palette setter FUN_006b1c70, zeroed in the raw
binary — row by row: with rows of 0 or less nothing runs; otherwise each of the
rows' iterations expands width bytes from a source cursor that advances one
width per iteration into consecutive words at a destination cursor that jumps
two pitch bytes per iteration (the pitch argument is doubled once up front). A
negative width skips the expansion but still advances the cursors. The oracle
scripts the table, pre-fills the destination with a sentinel and compares the
entire destination region against a Python model of the walk plus the untouched
source, on fixed cases covering zero width, negative rows and negative width,
with random padding after them. Six planted defects — an undoubled pitch, one
row fewer, a shifted table index, swapped colour halves, an unsigned width test
and a missing per-row source advance — each diverge on a fixed case. Checks
game.exe only; d2d has no counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B1DC0
TABLE = 0x96FA80               # 256 words, built at runtime by the palette setter
SRC_BASE = 0x40                # offset of the source inside its allocation; cursors walk both ways
DST_SIZE = 0xF0                # the compared part of the destination region
SRC_SPAN = 0xC0                # bytes behind the source cursor; the whole allocation is compared
SENTINEL_WORD = 0xBEEF         # each destination word starts as this

MUTATIONS = ("pitch_not_doubled", "rows_off_by_one", "table_index_shifted",
             "colour_halves_swapped", "width_signedness_lost", "src_not_advanced")

mutation = None


class CaseFailure(Exception):
    pass


def fixed_cases():
    """A normal two-row walk, width zero, negative rows and a negative width."""
    return [
        {"width": 3, "rows": 2, "pitch": 4},
        {"width": 0, "rows": 3, "pitch": 2},
        {"width": 2, "rows": -1, "pitch": 8},
        {"width": -2, "rows": 2, "pitch": 6},
    ]


def random_case(rnd):
    """Random small widths and row counts, pitch possibly tighter than the width."""
    return {
        "width": rnd.randrange(-3, 7),
        "rows": rnd.randrange(-2, 9),
        "pitch": rnd.randrange(0, 10),
    }


def pattern(offset):
    """The deterministic byte at one offset of the source allocation."""
    return (offset * 73 + 11) & 0xFF


def table_words(case):
    """The scripted 256-entry palette for one case."""
    seed = (case["width"] * 31 + case["rows"] * 7 + case["pitch"]) & 0xFF
    return [(((i * 0x111 + seed) ^ (seed * 0x9E)) & 0xFFFF) for i in range(256)]


def script_table(machine, words):
    """Write the scripted palette into the game's table region."""
    for i in range(0, 256, 2):
        machine.w32(TABLE + 2 * i, (words[i + 1] << 16) | words[i])


def model(case, words):
    """The destination word writes the walk should leave, in order."""
    width, rows, pitch = case["width"], case["rows"], case["pitch"]
    stride = pitch if mutation == "pitch_not_doubled" else 2 * pitch
    count = max(rows - 1, 0) if mutation == "rows_off_by_one" else max(rows, 0)
    writes = []
    for row in range(count):
        base_offset = SRC_BASE + (0 if mutation == "src_not_advanced" else row * width)
        span = abs(width) if mutation == "width_signedness_lost" else max(width, 0)
        for i in range(span):
            value = words[pattern(base_offset + i)]
            if mutation == "table_index_shifted":
                value = words[(pattern(base_offset + i) + 1) & 0xFF]
            if mutation == "colour_halves_swapped":
                value = ((value & 0xFF) << 8) | (value >> 8)
            writes.append((row * stride + 2 * i, value))
    return writes


def check_one(machine, state, case):
    """Script one case, run the function and compare the destination region."""
    words = table_words(case)
    script_table(machine, words)
    dst_start = state["dst"]
    for offset in range(0, DST_SIZE, 4):
        machine.w32(dst_start + offset, SENTINEL_WORD | (SENTINEL_WORD << 16))
    writes = model(case, words)
    machine.call(FUNC, case["width"], case["rows"], case["pitch"], 0x5A5A5A5A,
                 ecx=state["src"] + SRC_BASE, edx=dst_start, limit=4000)
    sentinel_pair = bytes((SENTINEL_WORD & 0xFF, SENTINEL_WORD >> 8))
    expected = bytearray(sentinel_pair * (DST_SIZE // 2))
    for address, value in writes:
        if 0 <= address < DST_SIZE - 1:
            expected[address] = value & 0xFF
            expected[address + 1] = (value >> 8) & 0xFF
    actual = bytes(machine.read(dst_start, DST_SIZE))
    if actual != bytes(expected):
        first = next(i for i in range(DST_SIZE) if actual[i] != expected[i])
        raise CaseFailure(f"case {case!r}: destination differs at +{first:#x}: "
                          f"{int.from_bytes(actual[first:first + 2], 'little'):#06x}, "
                          f"expected {int.from_bytes(expected[first:first + 2], 'little'):#06x}")
    if bytes(machine.read(state["src"], SRC_BASE + SRC_SPAN)) != state["src_copy"]:
        raise CaseFailure(f"case {case!r}: source region changed")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"case {case!r}: post-call ESP {esp:#x}")


def check(machine, count):
    """Fill the source once, run the fixed cases and random padding up to count."""
    state = {"src": machine.alloc(SRC_BASE + SRC_SPAN), "dst": machine.alloc(DST_SIZE + 0x20)}
    for offset in range(0, SRC_BASE + SRC_SPAN, 4):
        machine.w32(state["src"] + offset, struct_word(offset))
    state["src_copy"] = bytes(machine.read(state["src"], SRC_BASE + SRC_SPAN))
    rnd = random.Random(20261217)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rnd))
    for entry in cases:
        check_one(machine, state, entry)
    return len(cases)


def struct_word(offset):
    """Four deterministic source bytes as one word."""
    first = pattern(offset)
    second = pattern(offset + 1)
    third = pattern(offset + 2)
    fourth = pattern(offset + 3)
    return first | (second << 8) | (third << 16) | (fourth << 24)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_cases()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_006b1dc0 palette_rows_8_to_16")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()