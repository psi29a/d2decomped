# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004fdff0 of game.exe 1.14d against a model transcribed from its
disassembly.

Run: cd tools/emu && .venv/bin/python editbox_caret_pos.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004fdff0

`FUN_004fdff0` (855 bytes, 0x4fdff0..0x4fe34a, `RET 0x8`) answers one
question for a kind-1 control: where does the index kept at +0x25c sit
inside the control's rectangle? It takes the object in EBX — its one
caller `FUN_004ff050` keeps the control there and passes two output
pointers on the stack — and writes a pixel x and a pixel y through them.

The control's text is the 0x100 u16 buffer at +0x5c; +0x270 carries the
font the run measures with. Five collaborators are hooked, each with the
rule the disassembly and the existing rows give: `set_font`
(`FUN_00502ef0`), the font line height (`FUN_00501a40`), `wide_copy`
(`FUN_005267e0`), the narrowing pair (`FUN_00526f70` and
`FUN_00526f20`) and the glyph measure (`FUN_005017d0`, the sum of the
glyph widths, a linefeed counting nothing).

The walk measures one line at a time. It narrows the text once, then for
each line copies its characters into a 0x100 byte buffer, widens that
buffer and measures it, stopping at the character whose prefix width
reaches the inner width. When the index falls inside the line and no x
has been reported yet, x becomes the text origin plus that prefix width
and y the line's baseline. A line that reached the width adds one more
line height. A line ending in a carriage return then walks the breaks,
one line height per break, reporting the index just past a break while
the run stays inside the inner height.

The epilogue clamps: x loses the left edge and one, y gains the bottom
edge less the top and one, and each is then held between its margin and
the far edge less that margin. The returned EAX is the clamped y, or
-1 when no line reported an x.
"""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP)

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FDFF0
NAME = "editbox_caret_pos"
CALL_LIMIT = 400_000
M32 = 0xFFFFFFFF

# the hooked collaborators
SET_FONT = 0x502EF0          # set_font(ECX = the font id)
LINE_HEIGHT = 0x501A40       # the font TBL header byte +10
WIDE_COPY = 0x5267E0         # wide_copy(ECX dst, EDX src)
WIDE_TO_NARROW = 0x526F70    # (ECX dst bytes, EDX src u16, stack count), RET 4
NARROW_TO_WIDE = 0x526F20    # (ECX dst u16, EDX src bytes, stack count), RET 4
TEXT_WIDTH = 0x5017D0        # (ECX u16*, EDX count)

# the control's fields
KIND = 0x0
LEFT = 0xC
TOP = 0x10
RIGHT = 0x14
BOTTOM = 0x18
PAD_L = 0x40
PAD_R = 0x44
TEXT = 0x5C
CARET = 0x25C
FONT = 0x270
OBJ_SIZE = 0x300

STALL = 256                     # outer walks the model refuses to spin through
NARROW_COUNT = 0x100         # the text buffer's u16 count
WIDE_COUNT = 0x100           # the line buffer's byte count
LINE_H = 13                  # what the hooked line height returns
FONT_ID = 7
PROBE = 0x5F                 # the one character the base width measures

ALPHABET = tuple(range(0x20, 0x7F))


def wrap(value):
    return value & M32


def signed(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


def glyph_width(code):
    """The hooked measure: a linefeed is free, every other unit costs a
    value that depends on the unit."""
    if code == 0xA:
        return 0
    return 2 + (code % 6)


def measure(chars, count):
    """FUN_005017d0's rule over the first `count` units of `chars`."""
    if count <= 0:
        return 0
    return sum(glyph_width(code) for code in chars[:count])


def wide_to_narrow(chars, count):
    """FUN_00526f70's rule: the low byte of each unit, stopping at a 0."""
    out = bytearray(count)
    for index in range(count):
        code = chars[index] if index < len(chars) else 0
        if code == 0:
            break
        out[index] = code & 0xFF
    return out


def narrow_to_wide(src, count, beyond):
    """FUN_00526f20's rule: zero-extended bytes up to the 0 or the count,
    then a terminating 0 at the stop, or the last slot cleared when the
    source runs past the count."""
    stop = 0
    while stop < count and src[stop] != 0:
        stop += 1
    out = list(src[:stop])
    if stop < count:
        out.append(0)
    elif beyond != 0:
        out[count - 1] = 0
    return out


def clamp(value, margin, limit):
    """The epilogue's hold: the larger of the value and the margin, then
    the limit when that already reaches it."""
    top = value if signed(value) > signed(margin) else margin
    if signed(top) >= signed(limit):
        return limit
    if signed(value) <= signed(margin):
        return margin
    return value


def model(case, mutation=None):
    """The rule above, run on one case. Returns the observables."""
    text = case["text"]
    left, top, right, bottom = case["rect"]
    pad_l, pad_r = case["pads"]
    caret = case["caret"]

    origin = wrap(left + (left if mutation == "x_origin_raw" else pad_l))
    anchor = wrap(LINE_H + pad_r - bottom + top)
    first_pass = True
    cursor = anchor
    if mutation == "x0_pad_swap":
        cursor = anchor = wrap(LINE_H + pad_l - bottom + top)
    base = glyph_width(PROBE) + glyph_width(0)
    if mutation == "base_width_skip":
        base = 0
    elif mutation == "base_width_plus_one":
        base = glyph_width(PROBE) + 1
    narrow = wide_to_narrow(text, NARROW_COUNT)
    if mutation == "narrow_source_shift":
        narrow = wide_to_narrow(text[1:], NARROW_COUNT)
    limit_x = wrap(right - 2 * pad_l)
    limit_h = wrap(bottom - 2 * pad_r)
    if mutation == "limit_x_from_right":
        limit_x = wrap(right - pad_l)
    elif mutation == "limit_h_from_bottom":
        limit_h = wrap(bottom - pad_r)

    out_x = M32
    out_y = M32
    position = 0
    buffer_b = []
    if narrow[0] == 0 and mutation != "empty_text_goes":
        return {"x": out_x, "y": out_y, "eax": out_x,
                "font": (FONT_ID,), "copied": len(text) + 1}

    for _ in range(STALL):
        gate = wrap(cursor - wrap(anchor))
        if mutation == "gate_raw_cursor":
            gate = cursor
        held = wrap(bottom) if first_pass and mutation == "first_gate_bottom" \
            else limit_h
        first_pass = False
        if signed(gate) >= signed(held):
            break

        line_start = position
        buffer_c = [0] * WIDE_COUNT
        length = 0
        reached = 0
        while True:
            code = narrow[position]
            if code == 0 or code == 0xD or code == 0xA:
                break
            buffer_c[length] = code
            buffer_b = narrow_to_wide(buffer_c, WIDE_COUNT, narrow[0])
            if mutation == "n2w_count_is_length":
                buffer_b = narrow_to_wide(buffer_c, length, 0)
            width = measure(buffer_b, length) + base
            if mutation == "width_off_one":
                width = measure(buffer_b, length + 1) + base
            cut = (signed(width) >= signed(limit_x)
                   if mutation == "overflow_ge"
                   else signed(width) > signed(limit_x))
            if cut:
                if mutation != "overflow_flag_skip":
                    reached = 1
                break
            position += 1
            length += 1

        if out_x == M32 and mutation != "caret_recompute":
            offset = caret - line_start
            inside = 0 <= offset <= length
            if mutation == "caret_bound_lt":
                inside = 0 <= offset < length
            elif mutation == "caret_bound_ignore":
                inside = offset <= length
            elif mutation == "caret_absolute":
                offset = caret
                inside = 0 <= offset <= length
            if inside:
                out_x = origin if mutation == "caret_x_no_origin" else wrap(
                    origin + measure(buffer_b, offset))
                if mutation == "caret_x_base":
                    out_x = wrap(out_x + base)
                out_y = wrap(cursor + LINE_H) if mutation == "caret_y_after" else cursor

        if reached and mutation != "overflow_no_extra":
            cursor = wrap(cursor + LINE_H)

        if narrow[position] == 0xD:
            pair = position + 1 < len(narrow) and narrow[position + 1] == 0xA
            if mutation == "crlf_never":
                pair = False
            while True:
                step = 2 if pair else 1
                if pair and mutation == "crlf_index_off":
                    step = 1
                relative = wrap(wrap(cursor - wrap(anchor)) + LINE_H)
                if mutation == "advance_rel_raw":
                    relative = wrap(cursor + LINE_H)
                cursor = wrap(cursor + LINE_H)
                position += step
                if out_x == M32 and caret == position:
                    held = (signed(relative) <= signed(limit_h)
                            if mutation == "advance_bound_le"
                            else signed(relative) < signed(limit_h))
                    if held and mutation != "advance_no_x":
                        out_x = origin
                        out_y = wrap(cursor - LINE_H) if mutation == "advance_y_pre" \
                            else cursor
                code = narrow[position]
                if code != 0xD:
                    break
                if not pair:
                    continue
                if not (position + 1 < len(narrow)
                        and narrow[position + 1] == 0xA):
                    break

        if narrow[position] != 0:
            continue
        break
    else:
        return {"stalled": True}

    if out_x == M32:
        return {"x": out_x, "y": out_y, "eax": out_x,
                "font": (FONT_ID,), "copied": len(text) + 1}

    out_x = wrap(out_x - left - 1)
    if mutation == "clamp_x_keeps_edge":
        out_x = wrap(out_x - left)
    out_y = wrap(out_y + wrap(wrap(bottom - top) - 1))
    pad_x, pad_y = pad_l, pad_r
    limit_lo_x = wrap(wrap(right - pad_x) - 1)
    limit_hi_y = wrap(wrap(bottom - pad_y) - 1)
    if mutation == "clamp_limit_no_minus":
        limit_lo_x = wrap(right - pad_x)
        limit_hi_y = wrap(bottom - pad_y)
    elif mutation == "clamp_uses_other_pad":
        pad_x, pad_y = pad_r, pad_l
    elif mutation == "clamp_min_not_max":
        pad_x, pad_y = 0, 0
        limit_lo_x = wrap(wrap(right - pad_l) - 1)
        limit_hi_y = wrap(wrap(bottom - pad_r) - 1)
    held_x = clamp(out_x, pad_x, limit_lo_x)
    held_y = clamp(out_y, pad_y, limit_hi_y)
    if mutation == "ret_x_not_y":
        held_y = held_x
    return {"x": held_x, "y": held_y, "eax": held_y,
            "font": (FONT_ID,), "copied": len(text) + 1}


MUTATIONS = (
    "x_origin_raw",
    "x0_pad_swap",
    "base_width_skip",
    "base_width_plus_one",
    "narrow_source_shift",
    "limit_x_from_right",
    "limit_h_from_bottom",
    "first_gate_bottom",
    "gate_raw_cursor",
    "overflow_ge",
    "overflow_flag_skip",
    "overflow_no_extra",
    "n2w_count_is_length",
    "width_off_one",
    "caret_bound_lt",
    "caret_bound_ignore",
    "caret_absolute",
    "caret_x_no_origin",
    "caret_x_base",
    "caret_y_after",
    "caret_recompute",
    "crlf_never",
    "crlf_index_off",
    "advance_rel_raw",
    "advance_bound_le",
    "advance_no_x",
    "advance_y_pre",
    "empty_text_goes",
    "clamp_x_keeps_edge",
    "clamp_limit_no_minus",
    "clamp_uses_other_pad",
    "clamp_min_not_max",
    "ret_x_not_y",
)


class Rig:
    """One emulator for many runs: the hooks are registered once and read
    the per-run state."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        machine.hook(SET_FONT, self._set_font, 0)
        machine.hook(LINE_HEIGHT, self._line_height, 0)
        machine.hook(WIDE_COPY, self._wide_copy, 0)
        machine.hook(WIDE_TO_NARROW, self._wide_to_narrow, 1)
        machine.hook(NARROW_TO_WIDE, self._narrow_to_wide, 1)
        machine.hook(TEXT_WIDTH, self._text_width, 0)
        self.fonts = []
        self.heights = 0
        self.copied = 0

    def _set_font(self, e):
        self.fonts.append(e.mu.reg_read(UC_X86_REG_ECX) & M32)
        return 0

    def _line_height(self, e):
        self.heights += 1
        return LINE_H

    def _wide_copy(self, e):
        src = e.mu.reg_read(UC_X86_REG_EDX)
        count = 0
        while e.r16(src + 2 * count):
            count += 1
        self.copied = count + 1
        e.mu.mem_write(e.mu.reg_read(UC_X86_REG_ECX), b"\0\0" * (count + 1))
        return 0

    def _wide_to_narrow(self, e):
        src = e.mu.reg_read(UC_X86_REG_EDX)
        count = e.arg(0)
        chars = list(struct.unpack("<%dH" % count, bytes(e.read(src, 2 * count))))
        e.mu.mem_write(e.mu.reg_read(UC_X86_REG_ECX),
                       bytes(wide_to_narrow(chars, count)))
        return 0

    def _narrow_to_wide(self, e):
        src = e.mu.reg_read(UC_X86_REG_EDX)
        count = e.arg(0)
        raw = list(e.read(src, count))
        chars = narrow_to_wide(raw, count, e.mu.mem_read(src + count, 1)[0])
        e.mu.mem_write(e.mu.reg_read(UC_X86_REG_ECX),
                       struct.pack("<%dH" % len(chars), *chars))
        return 0

    def _text_width(self, e):
        count = e.mu.reg_read(UC_X86_REG_EDX)
        if count == 0:
            return 0
        ptr = e.mu.reg_read(UC_X86_REG_ECX)
        chars = list(struct.unpack("<%dH" % count, bytes(e.read(ptr, 2 * count))))
        return measure(chars, count)

    def run(self, case):
        machine = self.machine
        self.fonts = []
        self.heights = 0
        self.copied = 0
        obj = machine.alloc(OBJ_SIZE)
        machine.w32(obj + KIND, 1)
        machine.w32(obj + LEFT, wrap(case["rect"][0]))
        machine.w32(obj + TOP, wrap(case["rect"][1]))
        machine.w32(obj + RIGHT, wrap(case["rect"][2]))
        machine.w32(obj + BOTTOM, wrap(case["rect"][3]))
        machine.w32(obj + PAD_L, wrap(case["pads"][0]))
        machine.w32(obj + PAD_R, wrap(case["pads"][1]))
        machine.w32(obj + CARET, wrap(case["caret"]))
        machine.w32(obj + FONT, FONT_ID)
        text = case["text"] + [0]
        machine.mu.mem_write(obj + TEXT, struct.pack("<%dH" % len(text), *text))
        box = machine.alloc(8)
        machine.w32(box, M32)
        machine.w32(box + 4, M32)
        answer = machine.call(FUNC, box, box + 4, limit=CALL_LIMIT,
                              regs={"ebx": obj})
        return {"x": machine.r32(box), "y": machine.r32(box + 4),
                "eax": answer & M32, "font": tuple(self.fonts),
                "copied": self.copied, "heights": self.heights,
                "returned": machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC}


def case(**kw):
    base = {"text": [], "rect": (0, 0, 64, 40), "pads": (2, 2), "caret": 0}
    base.update(kw)
    return base


def fixed_cases():
    """The pinned cases: one per shape of text, index and geometry."""
    return [
        case(),
        case(text=[0x41], caret=0),
        case(text=[0x41, 0x42, 0x43], caret=3),
        case(text=list(b"AB\r\nCD"), caret=0),
        case(text=list(b"AB\r\nCD"), caret=2),
        case(text=list(b"AB\r\nCD"), caret=5),
        case(text=list(b"A\r\rB"), caret=3),
        case(text=list(b"A\rB"), caret=1),
        case(text=list(b"ABCDEFGH"), caret=4),
        case(text=list(b"ABCDEFGH"), caret=99),
        case(text=list(b"ABCDEFGH"), caret=-2),
        case(rect=(0, 0, 24, 40), text=list(b"ABCDEFGHIJ"), caret=3),
        case(rect=(0, 0, 8, 40), text=list(b"AB\r\nCD"), caret=2),
        case(rect=(0, 0, 64, 4), pads=(2, 20), text=list(b"AB\r\nCD"), caret=2),
        case(rect=(0, 0, 64, 40), pads=(0, 0), text=list(b"AB\r\nCD"), caret=2),
        case(rect=(20, 10, 90, 70), pads=(4, 3), text=list(b"XY\r\nZZ\r\nQQ"),
             caret=3),
        case(text=[0x41, 0xA, 0x42], caret=1, loop=True),
        case(text=list(b"A\r\r\nB"), caret=1, loop=True),
        case(text=list(b"A\r\n"), caret=3),
        case(text=list(b"\r\nAB"), caret=0),
        case(text=list(b"AB\r\nCD"), caret=4, rect=(0, 0, 64, 17),
             pads=(2, 2)),
        # the five below pin a margin, a width or a clamp that only shows
        # with one character in the box
        case(text=[0x41], rect=(0, 0, 64, 40), pads=(1, 5), caret=0),
        case(text=[0x41], rect=(0, 0, 8, 40), pads=(0, 0), caret=1),
        case(text=[0x41], rect=(0, 0, 19, 40), pads=(6, 2), caret=1),
        case(text=[0x41], rect=(0, 0, 19, 40), pads=(5, 1), caret=1),
        case(text=[0x41], rect=(20, 10, 90, 70), pads=(2, 2), caret=1),
    ]


def random_case(rng):
    parts = []
    for _ in range(rng.randint(0, 4)):
        parts.append("".join(chr(rng.choice(ALPHABET))
                             for _ in range(rng.randint(0, 12))))
    separator = rng.choice(("\r\n", "\r\n", "\r", ""))
    text = [ord(c) for c in separator.join(parts)]
    left = rng.randint(0, 40)
    top = rng.randint(0, 40)
    return case(
        text=text,
        rect=(left, top, left + rng.randint(1, 60), top + rng.randint(1, 60)),
        pads=(rng.randint(0, 6), rng.randint(0, 6)),
        caret=rng.randint(-2, len(text) + 2),
    )


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("x", "y", "eax"):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if key == "font":
        return f"got={list(got)} want={list(want)}"
    return f"got={got!r} want={want!r}"


MEMSET_CRT = (0x681EF0, 0x681F70)      # the CRT memset the stalled walk keeps calling


def loop_stall(rig, run, got):
    """A bare-LF fixture must stall in the walk's scan, not stop anywhere.

    The walk has read the line height and narrowed the text, then loops on the
    same non-advancing path; a further slice of instructions must neither reach
    the return stub nor advance the walk's counters.
    """
    if got["returned"]:
        return "a bare linefeed stopped the walk"
    if got["heights"] != 2 or got["copied"] == 0 or got["font"] != (FONT_ID,):
        return "the walk stalled before it measured the line and narrowed the text"
    machine = rig.machine
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    in_walk = FUNC <= eip < FUNC + 0x35B
    in_memset = MEMSET_CRT[0] <= eip < MEMSET_CRT[1]
    if not (in_walk or in_memset):
        return f"the budget ran out outside the LF scan (eip {eip:#x})"
    machine.mu.emu_start(eip, emu.RET_MAGIC, count=20000)
    if machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC:
        return "the scan got past its stall"
    if rig.heights != 2 or rig.copied != got["copied"]:
        return "the stalled walk advanced after the budget ran out"
    return None


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; compare the run against the
    model key by key. Return a message on the first difference, else
    None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, run in enumerate(cases):
        try:
            got = rig.run(run)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} did not return: {err}"
        if run.get("loop"):
            stalled = loop_stall(rig, run, got)
            if stalled:
                return f"case {number} FUN_{FUNC:08x}: {stalled}"
            continue
        try:
            want = model(run, mutation)
        except AssertionError as err:
            return f"case {number} FUN_{FUNC:08x} model: {err}"
        if want.get("stalled"):
            return (f"case {number} FUN_{FUNC:08x}: the mutated walk "
                    f"never settles")
        if not got["returned"]:
            return f"case {number} FUN_{FUNC:08x} did not return"
        for key in ("x", "y", "eax", "font", "copied"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["heights"] != 2:
            return f"case {number} FUN_{FUNC:08x} heights: the line height was not read twice"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {options.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()