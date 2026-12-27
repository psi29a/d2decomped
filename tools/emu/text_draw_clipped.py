# SPDX-License-Identifier: GPL-3.0-or-later
r"""Clipped text drawing on the character screen: FUN_00501fe0 of game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python text_draw_clipped.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 00501fe0

`FUN_00501fe0` (text_draw_clipped, 0x501fe0..0x502180, D2WinFont.cpp) is a
fastcall on ECX, the text: EDX is the line's left edge, `[esp+4]` the y it
starts at, `[esp+8]` the colour every glyph is drawn with, `[esp+0xc]` how far
the first glyph sits from that edge and `[esp+0x10]` the right edge measured
from the same place. It zeroes a 0x48-byte block (FUN_00681ef0) once, puts
`*[DAT_00841d88]` at its +0x34, and walks the text unit by unit until it has
seen `wide_length` of them or x passes that right edge.

Each unit is looked up in the glyph finder installed at DAT_00841da0 (the code
in ECX) and drawn by the cel renderer FUN_004f64b0 as (&block, x, y, -1, 5,
colour) only when x is above the left edge — a unit sitting exactly on it is
looked up, its advance byte added to x, and nothing is drawn, which drops the
first unit of every line after the first (bugs.md 163). The record's +3 byte
moves x on either way and its word at +8 becomes the block's +0. A 0x0a unit
draws nothing: x goes back to the left edge and y takes the step
`neg h; shl 4; imul 0x66666667; sar 2` of the font record's byte +0xa, negative
for the heights a font carries. A 0xff
unit is compared, one character, against DAT_008426e0 — the `c` FUN_00502c60
puts there at 0x502e9d: when they differ the 0xff is drawn as any other glyph,
and when they match the unit after it gives the colour (its value less 0x30, or
0 above 12) and neither is drawn.

The oracle plants the font id, its record, the finder's target and DAT_008426e0,
hooks the block fill, the wide count, the comparison and the renderer, and hands
out one fake record per lookup so every drawn glyph is told apart. Checks: the
block fill, every lookup and every draw with its coordinates and colour against
a model of the loop.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x501FE0
STOCK = bytes.fromhex("558bec83ec58")       # push ebp; mov ebp,esp; sub esp,0x58

WIDE_COUNT = 0x526800           # the units before the first zero
BLOCK_FILL = 0x681EF0           # memset(dst, byte, count), the caller cleans it
COMPARE_TEXT = 0x526540         # wcs_ncmp(one side in ECX, the other in EDX, a count)
RENDER = 0x4F64B0               # cel renderer: (&block, x, y, -1, 5, colour)
FINDER_SLOT = 0x841DA0          # the glyph finder the code calls through
FONT_TABLE = 0x841DB0           # one record pointer per font id, 0x14 bytes apart
FONT_ID = 0x72DFFC              # the current font
SOURCE_WORD = 0x841D88          # a pointer whose first dword lands at block +0x34
COLOUR_MARK = 0x8426E0          # the one character a 0xff unit is compared against

MARKER = 0xFF                   # the escape unit
LINEFEED = 0xA                  # the line break
DIGIT_BIAS = 0x30               # what a colour digit is counted from
COLOUR_LIMIT = 13               # a value at or above it drops the colour to 0
RECORD_SIZE = 0x16              # a fake record: its +3 advance, its +8 cel word
N_RECORDS = 48
MASK = 0xFFFFFFFF

PREFILL = 0xA5A5A5A5


class CaseFailure(Exception):
    pass


def mark_of(_case):
    """The character DAT_008426e0 holds: the `c` FUN_00502c60 writes there at 0x502e9d."""
    return 0x63


def line_step(height):
    """y's change on a line break: -16h through the IMUL 0x66666667 then SAR 2."""
    high = (((-16 * height) * 0x66666667) >> 32) & MASK
    if high >= 0x80000000:
        high -= 1 << 32
    shifted = (high >> 2) & MASK                  # the SAR 2 of EDX
    return (shifted + (1 if shifted >> 31 else 0)) & MASK


def advance_of(index):
    """The width byte a fake record carries, so every lookup moves x differently."""
    return 4 + (index % 12)


def cel_of(index):
    return (0xC0DE + index * 0x13) & 0xFFFF


class Case:
    """One run: the text and the four words and two registers it is called with."""

    def __init__(self, tag, units, left, y, colour, offset, right, height, font=1):
        self.tag = tag
        self.units = list(units)
        self.left = left
        self.y = y
        self.colour = colour
        self.offset = offset
        self.right = right
        self.height = height
        self.font = font


NAMED_CASES = (
    Case("an empty text", [], 100, 40, 2, 5, 60, 13),
    Case("one glyph", [0x41], 100, 40, 2, 5, 60, 13),
    Case("two glyphs", [0x41, 0x42], 100, 40, 2, 5, 60, 13),
    Case("the first glyph on the edge", [0x41, 0x42, 0x43], 100, 40, 2, 0, 60, 13),
    Case("a line break", [0x41, 0x42, LINEFEED, 0x43, 0x44], 100, 40, 2, 5, 90, 13),
    Case("a second line height", [0x41, LINEFEED, 0x42], 90, 70, 6, 3, 80, 21),
    Case("the colour mark matches", [0x41, MARKER, 0x63, 0x35, 0x42], 100, 40, 2, 5, 90, 13),
    Case("the colour mark misses", [0x41, MARKER, 0x64, 0x35, 0x42], 100, 40, 2, 5, 90, 13),
    Case("a digit ten to twelve", [0x41, MARKER, 0x63, 0x3A, 0x42], 100, 40, 7, 5, 90, 13),
    Case("a digit above the limit", [0x41, MARKER, 0x63, 0x41, 0x42], 100, 40, 7, 5, 90, 13),
    Case("the mark at the very end", [0x41, MARKER, 0x63], 100, 40, 4, 5, 90, 13),
    Case("a unit above 0x100", [0x41, 0x2603, 0x42], 100, 40, 2, 5, 90, 13),
    Case("the right edge cuts short", [0x41, 0x42, 0x43, 0x44, 0x45], 100, 40, 2, 5, 7, 13),
)


def make_case(rng):
    alphabet = (0x41, 0x42, 0x63, 0x64, MARKER, LINEFEED, 0x30, 0x39, 0x44, 0x2603)
    length = rng.randrange(0, 9)
    units = [rng.choice(alphabet) for _ in range(length)]
    if units and units[-1] == MARKER:
        units.append(rng.choice((0x63, 0x64)))          # a mark that ends the text has nothing to compare
    return Case("random", units, rng.randrange(60, 200), rng.randrange(0, 120),
                rng.randrange(0, 9), rng.randrange(0, 12), rng.randrange(4, 80),
                rng.choice((5, 13, 21)))


class Rig:
    """Runs the real function with every callee hooked and a fake record per lookup."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.rows = []
        self.case = None
        self.records = self.machine.alloc(N_RECORDS * RECORD_SIZE)
        head = bytes(self.machine.mu.mem_read(FUNC, len(STOCK)))
        if head != STOCK:
            raise CaseFailure(f"FUN_{FUNC:08x} does not open with the {head.hex()} this oracle reads")
        for index in range(N_RECORDS):
            body = bytearray(RECORD_SIZE)
            body[3] = advance_of(index)
            struct.pack_into("<H", body, 8, cel_of(index))
            self.machine.mu.mem_write(self.records + index * RECORD_SIZE, bytes(body))
        self.found = 0
        self.machine.hook(WIDE_COUNT, self.on_count, 0)
        self.machine.hook(BLOCK_FILL, self.on_fill, 0)
        self.machine.hook(COMPARE_TEXT, self.on_compare, 1)
        self.machine.hook(RENDER, self.on_render, 6)
        self.finder = self.machine.alloc(0x10)
        self.machine.hook(self.finder, self.on_finder, 0)

    # ---- what the hooks read ------------------------------------------
    def unit_count(self):
        units, index = self.case.units, 0
        while index < len(units) and units[index]:
            index += 1
        return index

    def on_count(self, machine):
        """wide_length: the units before the first zero word."""
        pointer = machine.mu.reg_read(emu.UC_X86_REG_ECX) & MASK
        count = 0
        while True:
            word = struct.unpack("<H", bytes(machine.mu.mem_read(pointer, 2)))[0]
            if not word:
                return count
            pointer += 2
            count += 1

    def on_fill(self, e):
        """The block fill: it zeroes what it is given, so a dropped one shows."""
        machine = e.mu
        machine.mem_write(e.arg(0), b"\xff" * (e.arg(2) & MASK) if e.arg(1) else b"\0" * (e.arg(2) & MASK))
        self.rows.append(("fill", e.arg(1), e.arg(2)))
        return PREFILL

    def on_compare(self, e):
        """The one-character comparison of a 0xff unit's follower."""
        left = struct.unpack("<H", bytes(e.mu.mem_read(e.mu.reg_read(emu.UC_X86_REG_ECX) & MASK, 2)))[0]
        right = struct.unpack("<H", bytes(e.mu.mem_read(e.mu.reg_read(emu.UC_X86_REG_EDX) & MASK, 2)))[0]
        self.rows.append(("compare", left, right, e.arg(0)))
        return 0 if left == right else (-1 if left < right else 1)

    def on_finder(self, machine):
        """The glyph finder: one record per lookup, and the code in ECX is the unit."""
        unit = machine.mu.reg_read(emu.UC_X86_REG_ECX) & MASK
        record = self.records + self.found * RECORD_SIZE
        self.rows.append(("glyph", unit, self.found))
        self.found += 1
        if self.found >= N_RECORDS:
            raise CaseFailure("more lookups than planted records")
        return record

    def on_render(self, e):
        """The renderer: its coordinates, the colour and what the block carries."""
        block = bytes(e.mu.mem_read(e.arg(0) & MASK, 0x48))
        self.rows.append(("draw", e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5),
                          struct.unpack_from("<H", block)[0], struct.unpack_from("<I", block, 0x34)[0]))
        return 0

    # ---- one run -------------------------------------------------------
    def run(self, case):
        self.case = case
        self.rows = []
        self.found = 0
        machine = self.machine
        words = struct.pack("<%dH" % (len(case.units) + 1), *(case.units + [0]))
        text = machine.alloc(len(words) + 0x40)
        machine.mu.mem_write(text, words + bytes(range(1, 0x40)))
        machine.w32(FONT_ID, case.font)
        font_record = machine.alloc(RECORD_SIZE * 2)
        body = bytearray(RECORD_SIZE * 2)
        body[0xA] = case.height
        body[0xB] = (case.height ^ 0x5C) & 0xFF
        machine.mu.mem_write(font_record, bytes(body))
        machine.w32(FONT_TABLE + case.font * 0x14, font_record)
        source = machine.alloc(8)
        machine.w32(source, PREFILL ^ 0x5A5A5A5A)
        machine.w32(SOURCE_WORD, source)
        machine.mu.mem_write(COLOUR_MARK, struct.pack("<HH", mark_of(case), 0))
        machine.w32(FINDER_SLOT, self.finder)
        machine.call(FUNC, case.y, case.colour, case.offset, case.right, ecx=text, edx=case.left, limit=400_000)
        return list(self.rows)

class Model:
    """The lookups and draws one case should produce, with mutation hooks."""

    def __init__(self, case, mutation=None):
        self.case = case
        self.m = mutation

    def build(self):
        case, mutation = self.case, self.m
        units = list(case.units)
        total = 0
        while total < len(units) and units[total]:
            total += 1
        rows = [("fill", 0, 0x48)]
        left, y = case.left, case.y
        right = (case.offset + case.right) & MASK if mutation == "right_edge_from_the_offset" \
            else (case.left + case.right) & MASK
        x = left if mutation == "first_glyph_on_the_edge" else (left + case.offset) & MASK
        colour = case.colour
        found = cursor = index = 0

        def unit_at(position):
            return units[position] if position < len(units) else 0

        def draw(word):
            nonlocal found, x
            rows.append(("glyph", word, found))
            record = found
            found += 1
            drawn = mutation != "gate_dropped" and x > left
            if drawn:
                source = 0 if mutation == "source_word_dropped" else (PREFILL ^ 0x5A5A5A5A) & MASK
                rows.append(("draw", x, y, MASK, 5, colour, cel_of(record), source))
            step = 0 if mutation == "width_byte_shifted" else advance_of(record)
            x = (x + step) & MASK

        def line_break():
            nonlocal x, y
            height = (case.height ^ 0x5C) & 0xFF if mutation == "step_from_the_byte_above" else case.height
            step = line_step(height)
            y = (y + (-step if mutation == "step_sign_flipped" else step)) & MASK
            x = x if mutation == "the_edge_kept" else left

        def colour_digit():
            nonlocal colour
            value = unit_at(cursor) - DIGIT_BIAS        # a 32-bit EDI: negative when the word is below 0x30
            limit = 10 if mutation == "the_colour_limit_is_ten" else COLOUR_LIMIT
            colour = (value & MASK) if (value < limit or mutation == "a_high_digit_keeps_its_value") else 0

        while (index < total or mutation == "empty_text_still_draws") and x <= right:
            word = unit_at(cursor)
            cursor += 1
            index += 1
            if word == MARKER:
                follower = unit_at(cursor)
                rows.append(("compare", follower, mark_of(case), 1))
                matched = follower == mark_of(case)
                if mutation == "the_mark_always_matches":
                    matched = True
                elif mutation == "the_mark_never_matches":
                    matched = False
                cursor += 1
                index += 1
                if not matched:
                    if mutation != "a_miss_keeps_its_follower":
                        cursor -= 1
                        index -= 1
                    draw(MARKER)
                    continue
                if index >= total and mutation != "empty_text_still_draws":
                    colour = 0
                    continue
                colour_digit()
                cursor += 1
                index += 1
                continue
            if word == LINEFEED:
                line_break()
                continue
            draw(word)
        return rows

MUTANTS = (
    ("draws the glyph that sits on the left edge", "gate_dropped"),
    ("measures the right edge from the offset", "right_edge_from_the_offset"),
    ("starts the first glyph on the edge", "first_glyph_on_the_edge"),
    ("reads a record's width from +4", "width_byte_shifted"),
    ("leaves x where it is at a line break", "the_edge_kept"),
    ("reads the line height from the byte above", "step_from_the_byte_above"),
    ("steps y the other way at a line break", "step_sign_flipped"),
    ("takes every 0xff unit for a colour mark", "the_mark_always_matches"),
    ("takes no 0xff unit for a colour mark", "the_mark_never_matches"),
    ("counts a missed mark's follower as consumed", "a_miss_keeps_its_follower"),
    ("takes the colour digit for itself", "the_colour_limit_is_ten"),
    ("keeps a digit above the limit as the colour", "a_high_digit_keeps_its_value"),
    ("draws an empty text's first word", "empty_text_still_draws"),
    ("reads a record's width from +4", "width_byte_shifted"),
    ("leaves the block's +0x34 word at what the fill put there", "source_word_dropped"),
)


def check_case(rig, case, mutation=None):
    """One case: every lookup and draw against the model."""
    got = rig.run(case)
    want = Model(case, mutation).build()
    if got != want:
        first = next((i for i in range(max(len(got), len(want)))
                      if (got[i] if i < len(got) else None) != (want[i] if i < len(want) else None)), 0)
        raise CaseFailure(f"{case.tag}: row {first} — got {got[first:first + 3]}, expected {want[first:first + 3]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    cases = list(NAMED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for case in cases:
        try:
            check_case(rig, case)
        except CaseFailure as err:
            raise SystemExit(f"case {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} text_draw_clipped")

    if args.mutation_check:
        for description, mutation in MUTANTS:
            caught = None
            for case in cases:
                try:
                    check_case(rig, case, mutation)
                except CaseFailure as err:
                    caught = str(err)
                    break
            if caught is None:
                raise CaseFailure(f"mutant {description} ({mutation}) was not caught")
            print(f"mutant {description}: caught — {caught}")
        print("mutants ok")


if __name__ == "__main__":
    main()