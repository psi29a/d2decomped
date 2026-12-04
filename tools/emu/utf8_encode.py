# SPDX-License-Identifier: GPL-3.0-or-later
"""Check FUN_00526190 (one 16-bit unit to UTF-8) against d2d's tbl::append_unit.

Run from tools/emu after setting D2_MPQ_DIR:
    uv run python utf8_encode.py --mutation-check

FUN_00526190 takes the unit on the stack (ret 4) and the output in EAX, walks
the table at 0x7309b8 (16-byte rows: u16 lead mask, u16 lead bits, i32 shift,
i32 the row's highest code; a zero mask ends it) to the first row whose highest
code is at least the unit, writes the lead byte and a 0x80 | 6 bits byte per
6 of shift, and returns the bytes written (-1 past the table, which no 16-bit
unit reaches). It runs natively on every unit 0..0xffff; the model is
text_units.hpp's append_unit.
"""
import argparse

import emu

ENCODE = 0x526190
LIMIT = 200


def append_unit(unit, mutation=None):
    """text_units.hpp's append_unit, with the mutants the check must catch."""
    two_bytes_from = 0x7FF if mutation == "two_byte_short" else 0x800
    if unit < 0x80:
        return bytes([unit])
    if unit < two_bytes_from:
        return bytes([0xC0 | unit >> 6, 0x80 | (unit & 0x3F)])
    middle = unit >> 6 if mutation == "no_mask" else unit >> 6 & 0x3F
    return bytes([0xE0 | unit >> 12, 0x80 | (middle & 0xFF), 0x80 | (unit & 0x3F)])


def run_all():
    """Every unit's bytes as FUN_00526190 writes them."""
    machine = emu.Emu()
    out = machine.alloc(0x10)
    written = []
    for unit in range(0x10000):
        count = machine.call(ENCODE, unit, regs={"eax": out}, limit=LIMIT)
        if count in (0, 0xFFFFFFFF) or count > 6:
            raise SystemExit(f"FAIL: unit {unit:#x}: count {count:#x}")
        written.append(machine.read(out, count))
    return written


def check(written, mutation=None):
    """The units whose bytes differ from the model."""
    return [(unit, got.hex(), append_unit(unit, mutation).hex()) for unit, got in enumerate(written) if got != append_unit(unit, mutation)]


def main():
    """Run every unit, then (--mutation-check) require each mutant to be caught."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    written = run_all()
    differ = check(written)
    if differ:
        raise SystemExit(f"FAIL: {len(differ)} units differ, first {differ[0]}")
    print("ok: 65536 FUN_00526190 units match append_unit")
    if args.mutation_check:
        for mutation in ("two_byte_short", "no_mask"):
            caught = check(written, mutation)
            if not caught:
                raise SystemExit(f"mutation {mutation}: NOT caught")
            print(f"mutation {mutation}: caught ({len(caught)} differ)")


if __name__ == "__main__":
    main()
