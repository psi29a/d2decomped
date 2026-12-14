# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00512430 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python dd_debug_font_build.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00512430

`FUN_00512430` builds the DirectDraw debug font (Src/ddDebugFont.cpp). It takes
no arguments and ends in a plain `RET`. Steps, in order:

1.  `CreateDCA("DISPLAY", 0, 0, 0)` gives the screen DC, then
    `CreateFontA(10, 0, 0, 0, 400, 0, 0, 0, 0, 0, 0, 0, 1, "Courier")` the face.
2.  `CreateBitmap(8, 16, 1, 8, 0)` makes an 8 by 16 monochrome bitmap. The
    first `SelectObject(dc, font)` selects the face from step 1 and the second
    `SelectObject(dc, bitmap)` the bitmap; both results are dropped.
3.  `SetTextColor(dc, DAT_0x72f7f0)`, `SetBkColor(dc, DAT_0x8815a8)` and
    `SetBkMode(dc, 2)`; `SetRect(&rect, 0, 0, 8, 16)`.
4.  The debug allocator `FUN_0040b380` (ECX 0x3000, EDX the tag
    ".\\Src\\ddDebugFont.cpp", stack 0x3a and 0) answers the glyph block, which
    goes to DAT_0x8815ac.
5.  For each character 0x20..0x7f: `DrawTextA(dc, &code, 1, &rect, 0)`, then
    16 rows of 8 columns of `GetPixel(dc, column, row)`; a pixel equal to
    DAT_0x72f7f0 stores 0xff at the write cursor, any other stores 0. The
    cursor walks the block front to back, so a glyph is 128 bytes and the block
    is 96 glyphs. The glyph's byte offset goes to the table at DAT_0x8812a8,
    index code - 0x20, and the offset grows by 0x80.
6.  `GetCharWidthA(dc, 0x20, 0x7f, DAT_0x881428)`, then `DeleteObject` on the
    bitmap and on the face, then `DeleteDC`.

The oracle answers the thirteen GDI and USER32 imports and the allocator with
Python stubs, keeps a raster of its own for the drawn character, and requires
the call sequence with its arguments, the whole 0x3000-byte block, the 96
table dwords, the 96 width dwords and the four globals to match the model.
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x512430

INK_G = 0x72F7F0               # DAT_0x72f7f0, the ink colour
PAPER_G = 0x8815A8             # DAT_0x8815a8, the paper colour
GLYPH_TAB = 0x8812A8           # 96 dwords: each glyph's byte offset
WIDTH_TAB = 0x881428           # GetCharWidthA's destination, 96 dwords
FONT_PTR_G = 0x8815AC          # DAT_0x8815ac, the glyph block

ALLOC = 0x40B380               # the debug allocator, ret 8: size, tag, line, flag
TAG = 0x6DE1D0                 # ".\Src\ddDebugFont.cpp"
DRIVER = 0x6DE1E8              # "DISPLAY"
FACE = 0x6DD52C                # "Courier"
ALLOC_LINE = 0x3A

FIRST, LAST = 0x20, 0x7F
GLYPHS = LAST - FIRST + 1                  # 96 characters
COLS, ROWS = 8, 16
GLYPH_BYTES = COLS * ROWS                  # 0x80
BUFFER_BYTES = GLYPHS * GLYPH_BYTES        # 0x3000
PATTERN = 0xA5                             # block and table prefill
TAB_FILL = 0xDEADB000                      # the two dword tables' prefill base
OLD_OBJECT = 0x5EED5EED                    # what SelectObject hands back
FONT_HEIGHT, FONT_WEIGHT, FONT_PITCH = 0xA, 0x190, 0x1
BK_MODE = 2


class CaseFailure(Exception):
    """A case the exe answered differently from the model."""


def raster(case, code, x, y):
    """The pixel the DrawTextA stub leaves at (x, y) for `code`."""
    ink = case["ink"]
    if case["pattern"] == 0:
        return ink if (code ^ x ^ y) & 1 else 0
    if case["pattern"] == 1:
        return ink if (x + y) % 5 == 0 else 0x00FF0000
    if case["pattern"] == 2:
        return 0x00FF0000 if x < COLS // 2 else ink
    return ink if code == FIRST else 0


def widths(case, lo, hi):
    return [case["width_base"] + (code % 4) for code in range(lo, hi + 1)]


def slot_for(machine, name):
    (address,) = [a for a, (n, _) in machine.slots.items() if n == name]
    return address


def install(machine, state, case):
    """Answer the imports the function calls, recording what it asked for."""

    def create_dca(e):
        state["events"].append(("CreateDCA", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return case["handles"][0], 4

    def create_font(e):
        state["events"].append(("CreateFontA",) + tuple(e.arg(i) for i in range(14)))
        return case["handles"][1], 14

    def create_bitmap(e):
        state["events"].append(("CreateBitmap",) + tuple(e.arg(i) for i in range(5)))
        return case["handles"][2], 5

    def select_object(e):
        state["events"].append(("SelectObject", e.arg(0), e.arg(1)))
        return OLD_OBJECT, 2

    def set_text_colour(e):
        state["events"].append(("SetTextColor", e.arg(0), e.arg(1)))
        return 0, 2

    def set_bk_colour(e):
        state["events"].append(("SetBkColor", e.arg(0), e.arg(1)))
        return 0, 2

    def set_bk_mode(e):
        state["events"].append(("SetBkMode", e.arg(0), e.arg(1)))
        return 1, 2

    def set_rect(e):
        values = [e.arg(i) for i in range(1, 5)]
        machine.mu.mem_write(e.arg(0), struct.pack("<4i", *values))
        state["events"].append(("SetRect",) + tuple(values))
        return 1, 5

    def alloc_block(e):
        size = machine.mu.reg_read(UC_X86_REG_ECX)
        tag = machine.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("Alloc", size, tag, e.arg(0), e.arg(1)))
        block = machine.alloc(size)
        machine.mu.mem_write(block, bytes([PATTERN]) * size)
        state["buffer"] = block
        return block

    def draw_text(e):
        code = machine.read(e.arg(1), 1)[0]
        rect = struct.unpack("<4i", machine.read(e.arg(3), 16))
        state["code"] = code
        state["events"].append(("DrawTextA", e.arg(0), code, e.arg(2), e.arg(4)) + rect)
        return len(rect), 5

    def get_pixel(e):
        if e.arg(0) != case["handles"][0]:
            raise SystemExit(f"GetPixel on the wrong DC {e.arg(0):#x}")
        want = (state["pending"] % COLS, state["pending"] // COLS)
        if (e.arg(1), e.arg(2)) != want:
            raise SystemExit(f"GetPixel at ({e.arg(1)}, {e.arg(2)}), want {want}")
        state["pending"] += 1
        if state["pending"] == GLYPH_BYTES:
            state["events"].append(("GetPixels", state["pending"]))
            state["pending"] = 0
        return raster(case, state["code"], e.arg(1), e.arg(2)), 3

    def get_char_width(e):
        lo, hi = e.arg(1), e.arg(2)
        machine.mu.mem_write(e.arg(3), struct.pack("<%di" % (hi - lo + 1), *widths(case, lo, hi)))
        state["events"].append(("GetCharWidthA", e.arg(0), lo, hi, e.arg(3), hi - lo + 1))
        return 0, 4

    def delete_object(e):
        state["events"].append(("DeleteObject", e.arg(0)))
        return 1, 1

    def delete_dc(e):
        state["events"].append(("DeleteDC", e.arg(0)))
        return 1, 1

    for name, handler in (("CreateDCA", create_dca), ("CreateFontA", create_font),
                          ("CreateBitmap", create_bitmap), ("SelectObject", select_object),
                          ("SetTextColor", set_text_colour), ("SetBkColor", set_bk_colour),
                          ("SetBkMode", set_bk_mode), ("SetRect", set_rect),
                          ("DrawTextA", draw_text), ("GetPixel", get_pixel),
                          ("GetCharWidthA", get_char_width), ("DeleteObject", delete_object),
                          ("DeleteDC", delete_dc)):
        address = slot_for(machine, name)
        machine.slots[address] = (name, handler)
    machine.hook(ALLOC, alloc_block, 2)


def plan(state, case, mutation=None):
    """What FUN_00512430 asks for and writes on these inputs."""
    ev = []
    hdc, font, bitmap = case["handles"]
    ev.append(("CreateDCA", DRIVER, 0, 0, 0))

    height, weight, pitch, face = FONT_HEIGHT, FONT_WEIGHT, FONT_PITCH, FACE
    if mutation == "font_height_11":
        height = 0xB
    elif mutation == "font_weight_300":
        weight = 0x12C
    elif mutation == "font_pitch_default":
        pitch = 0
    elif mutation == "font_face_shifted":
        face = FACE + 4
    ev.append(("CreateFontA", height, 0, 0, 0, weight, 0, 0, 0, 0, 0, 0, 0, pitch, face))

    ev.append(("CreateBitmap", COLS, ROWS, 1, 8, 0))
    ev.append(("SelectObject", hdc, font))
    if mutation != "select_object_once":
        ev.append(("SelectObject", hdc, bitmap))

    ink = case["ink"]
    if mutation == "ink_from_paper":
        ink = case["paper"]
    ev.append(("SetTextColor", hdc, ink))
    ev.append(("SetBkColor", hdc, case["paper"]))
    ev.append(("SetBkMode", hdc, 1 if mutation == "bk_mode_opaque" else BK_MODE))

    rect = (0, 0, COLS, ROWS)
    if mutation == "rect_right_seven":
        rect = (0, 0, COLS - 1, ROWS)
    ev.append(("SetRect",) + rect)

    size = BUFFER_BYTES
    if mutation == "alloc_size_half":
        size = BUFFER_BYTES // 2
    ev.append(("Alloc", size, TAG, ALLOC_LINE, 0))

    glyphs, first = GLYPHS, FIRST
    if mutation == "glyph_count_95":
        glyphs -= 1
    elif mutation == "glyph_count_97":
        glyphs += 1
    elif mutation == "code_start_0x21":
        first += 1

    rows = ROWS
    if mutation == "rows_eight":
        rows = 8

    block = bytearray(bytes([PATTERN]) * BUFFER_BYTES)
    table = bytearray()
    offset = 0
    for index in range(glyphs):
        code = first + index
        ev.append(("DrawTextA", hdc, code & 0xFF, 1, 0) + rect)
        ev.append(("GetPixels", COLS * rows))
        for row in range(rows):
            for column in range(COLS):
                if mutation == "raster_transposed":
                    drawn = raster(case, code, row, column)
                elif mutation == "ink_test_inverted":
                    drawn = 0 if raster(case, code, column, row) == ink else 0xFFFFFFFF
                else:
                    drawn = raster(case, code, column, row)
                if offset < BUFFER_BYTES:      # a mutant glyph count runs past the block
                    block[offset] = 0xFF if drawn == ink else 0
                offset += 1
        table += struct.pack("<I", _offset(index, mutation))

    lo, hi = FIRST, LAST
    if mutation == "width_range_0x21":
        lo += 1
    ev.append(("GetCharWidthA", hdc, lo, hi, WIDTH_TAB, hi - lo + 1))

    ev.append(("DeleteObject", bitmap))
    if mutation == "delete_order_swapped":
        ev[-1] = ("DeleteObject", font)
        ev.append(("DeleteObject", hdc))
    else:
        ev.append(("DeleteObject", font))
    ev.append(("DeleteDC", hdc))

    if state["buffer"] is None:
        raise CaseFailure("the allocator was never called")
    return dict(events=ev, block=bytes(block), table=bytes(table),
                font_ptr=state["buffer"],
                widths=struct.pack("<%di" % (hi - lo + 1), *widths(case, lo, hi)))


def _offset(index, mutation):
    """The byte offset recorded in table slot `index`."""
    if mutation == "glyph_step_0x40":
        return index * 0x40
    if mutation == "table_offset_plus_one":
        return index * GLYPH_BYTES + 1
    return index * GLYPH_BYTES


MUTATIONS = (
    "font_height_11",
    "font_weight_300",
    "font_pitch_default",
    "font_face_shifted",
    "select_object_once",
    "ink_from_paper",
    "bk_mode_opaque",
    "rect_right_seven",
    "alloc_size_half",
    "glyph_count_95",
    "glyph_count_97",
    "code_start_0x21",
    "rows_eight",
    "raster_transposed",
    "ink_test_inverted",
    "glyph_step_0x40",
    "table_offset_plus_one",
    "width_range_0x21",
    "delete_order_swapped",
)


def run_case(machine, state, case, mutation=None):
    """One call of the function, then the model's verdict on it."""
    state["events"] = []
    state["buffer"] = None
    state["pending"] = 0
    state["code"] = 0

    machine.w32(INK_G, case["ink"])
    machine.w32(PAPER_G, case["paper"])
    machine.w32(FONT_PTR_G, 0x1BADBEEF)
    for table in (GLYPH_TAB, WIDTH_TAB):
        machine.mu.mem_write(table, b"".join(struct.pack("<I", TAB_FILL + 4 * i)
                                             for i in range(GLYPHS)))

    install(machine, state, case)
    machine.call(ADDR, limit=4_000_000)

    want = plan(state, case, mutation)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")

    got_events = state["events"]
    if got_events != want["events"]:
        index = next((i for i in range(min(len(got_events), len(want["events"])))
                      if got_events[i] != want["events"][i]), min(len(got_events), len(want["events"])))
        got = got_events[index] if index < len(got_events) else None
        expected = want["events"][index] if index < len(want["events"]) else None
        raise CaseFailure(f"call {index} differs:\n  got  {got}\n  want {expected}")

    block = machine.read(state["buffer"], BUFFER_BYTES)
    if block != want["block"]:
        diff = next(i for i in range(BUFFER_BYTES) if block[i] != want["block"][i])
        raise CaseFailure(f"the glyph block differs at {diff:#x}: "
                          f"got {block[diff]:#04x}, want {want['block'][diff]:#04x}")
    table = machine.read(GLYPH_TAB, GLYPHS * 4)
    if table != want["table"]:
        diff = next(i for i in range(0, len(table), 4) if table[i:i + 4] != want["table"][i:i + 4])
        raise CaseFailure(f"the offset table differs at slot {diff // 4:#x}")
    got_widths = machine.read(WIDTH_TAB, GLYPHS * 4)
    if got_widths != want["widths"]:
        raise CaseFailure("the width table differs")
    if machine.r32(FONT_PTR_G) != want["font_ptr"]:
        raise CaseFailure(f"DAT_0x8815ac = {machine.r32(FONT_PTR_G):#x}, "
                          f"want {want['font_ptr']:#x}")
    if machine.r32(INK_G) != case["ink"]:
        raise CaseFailure("DAT_0x72f7f0 was modified")
    if machine.r32(PAPER_G) != case["paper"]:
        raise CaseFailure("DAT_0x8815a8 was modified")
    if machine.mu.reg_read(UC_X86_REG_EAX) != 1:
        raise CaseFailure(f"EAX = {machine.mu.reg_read(UC_X86_REG_EAX):#x}, want 1")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--exe", type=Path, default=None)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    fixed = [make(ink, paper, pattern, base) for ink, paper, pattern, base in (
        (0x00FFFFFF, 0x00000000, 0, 7),
        (0x00FF0000, 0x00FFFFFF, 1, 0),
        (0x0000FF00, 0x00112233, 2, 12),
        (0x00000000, 0x00FFFFFF, 3, 3),
        (0x80112233, 0x7FFEEDDC, 0, 9),
        (0x00FFFFFF, 0x00FFFFFF, 1, 5),
    )]

    rng = random.Random(args.seed)
    cases = list(fixed)
    for _ in range(max(0, args.count - len(fixed))):
        ink = rng.choice([rng.randrange(1 << 24, 1 << 32), rng.randrange(1 << 24)])
        paper = rng.randrange(1 << 24, 1 << 32)
        cases.append(make(ink, paper, rng.randrange(4), rng.randrange(16)))

    for index, case in enumerate(cases):
        try:
            run_case(machine, case["state"], case, None)
        except CaseFailure as error:
            raise SystemExit(f"case {index}: FAIL: {error}") from None
    print(f"ok: {len(cases)} cases")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught_at = None
            for index, case in enumerate(cases):
                try:
                    run_case(machine, case["state"], case, mutation)
                except CaseFailure:
                    caught_at = index
                    break
            if caught_at is None:
                raise SystemExit(f"mutant {mutation}: not caught")
            print(f"mutant {mutation}: caught by case {caught_at}")
        print(f"{len(MUTATIONS)} mutants caught")


def make(ink, paper, pattern, width_base):
    return dict(ink=ink, paper=paper, pattern=pattern, width_base=width_base,
                handles=(0x1100, 0x2200, 0x3300), state={})


if __name__ == "__main__":
    main()
