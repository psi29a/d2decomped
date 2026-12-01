# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's two glyph finders against d2d's (d2d::font::Font::find).

Run: uv run python font_glyph_find.py [--exe /path/to/Game.exe] [--mutation-check]

The current font (DAT_0072dffc, 0 here) has its .tbl at DAT_00841db0 and
its 14-byte records at DAT_00841db4 (the .tbl + 0xc, FUN_005013a0). A
finder takes the code in CX and returns a record's address:

- LAB_00501650 (the Latin languages'): a code up to 0xff is the record at
  that index, any other record 0.
- FUN_00501690 (the others'): a binary search by the records' first word
  over the .tbl's count (+8), at most 1001 steps; a miss is the record at
  +0x1b2, record 31.

Each runs on typed-in fonts (no game data): every code 0..0x1ff and some
past it, ECX's high word set to junk, for the Latin finder; for the search,
sorted records with gaps, every code from below the first to past the last,
counts 0, 1, 32 and less than the records written. Compared by record index
with a Python model of components/font/font.hpp's find (which returns
nullptr for record 31 when a font has fewer than 32 records; game.exe
reads past them; not run here).

`--mutation-check` plants one defect at a time in the model and requires
the check to fail on it.
"""
import argparse
import struct
import sys

import emu

if not __debug__:
    sys.exit("font_glyph_find.py requires assertions; do not use python -O")

LATIN_FINDER, SEARCH_FINDER = 0x501650, 0x501690
CURRENT_FONT = 0x72DFFC
FONT_TBL, FONT_RECORDS = 0x841DB0, 0x841DB4
RECORD = 14
MISS = 0x1B2 // RECORD   # 31

mutation = None


class Mismatch(Exception):
    """A check disagreed with the model."""


def model_latin(code):
    """Font::find with search off."""
    if mutation == "latin_limit_7f":
        return code if code <= 0x7F else 0
    return code if code <= 0xFF else 0


def model_search(codes, count, code):
    """Font::find with search on: the index found, or 31."""
    low, high = 0, min(count, len(codes)) - 1
    if mutation == "search_whole_file":
        high = len(codes) - 1
    steps = 1
    while low <= high and steps <= 0x3E9:
        middle = (low + high) // 2
        if code == codes[middle]:
            return middle
        if code < codes[middle]:
            high = middle - 1
        else:
            low = middle + 1
        steps += 1
    return 0 if mutation == "search_miss_zero" else MISS


def install(engine, codes, count):
    """A .tbl with these record codes and header count, as the current font."""
    tbl = bytearray(b"Woo!\x01\x00\x00\x00") + struct.pack("<H", count) + b"\x0a\x14"
    for code in codes:
        tbl += struct.pack("<HBBB", code, 0, 8, 10) + b"\x00" * 9
    base = engine.alloc(len(tbl) + 0x200)
    engine.mu.mem_write(base, bytes(tbl))
    engine.w32(CURRENT_FONT, 0)
    engine.w32(FONT_TBL, base)
    engine.w32(FONT_RECORDS, base + 0xC)
    return base + 0xC


def found(engine, finder, records, code):
    """The finder's record index for `code` (ECX's high word junk)."""
    address = engine.call(finder, ecx=0xBEEF0000 | code)
    offset = address - records
    if offset % RECORD:
        raise Mismatch(f"{finder:#x} code {code:#x}: {address:#x} isn't on a record")
    return offset // RECORD


def check_latin(engine):
    records = install(engine, list(range(256)), 256)
    cases = 0
    for code in list(range(0x200)) + [0x416, 0x4E00, 0xFF0C, 0xFFFF]:
        got, want = found(engine, LATIN_FINDER, records, code), model_latin(code)
        if got != want:
            raise Mismatch(f"LAB_00501650 code {code:#x}: game record {got}, model {want}")
        cases += 1
    return cases


def check_search(engine):
    cases = 0
    wide = [0x20 + index * 7 for index in range(40)] + [0x400 + index * 3 for index in range(60)] + [0x4E00 + index for index in range(100)]
    fonts = [(wide, len(wide)), (wide, 120), (wide, 32), (wide[:40], 1), (wide[:40], 0)]
    for codes, count in fonts:
        records = install(engine, codes, count)
        probes = sorted({code + delta for code in codes for delta in (-1, 0, 1)} | {0, 0x7F, 0xFFFF})
        for code in probes:
            if not 0 <= code <= 0xFFFF:
                continue
            got, want = found(engine, SEARCH_FINDER, records, code), model_search(codes, count, code)
            if got != want:
                raise Mismatch(f"FUN_00501690 count {count} code {code:#x}: game record {got}, model {want}")
            cases += 1
    return cases


def run(exe):
    engine = emu.Emu(exe=exe)
    return check_latin(engine) + check_search(engine)


MUTATIONS = ("latin_limit_7f", "search_whole_file", "search_miss_zero")


def main():
    global mutation
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    print(f"font_glyph_find: {run(args.exe)} cases match")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                run(args.exe)
            except Mismatch as error:
                print(f"mutation {name}: caught ({error})")
                continue
            finally:
                mutation = None
            sys.exit(f"mutation {name}: not caught")
    return 0


if __name__ == "__main__":
    sys.exit(main())
