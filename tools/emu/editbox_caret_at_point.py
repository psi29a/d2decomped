# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004fe3b0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python editbox_caret_at_point.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004fe3b0

`FUN_004fe3b0` is the point-to-caret walk of a kind-1 edit box: three stack words
(`RET 0xc`), the record `&{box, message}`, an x and a y in box space. `d2d_editbox_click_at`
(FUN_004fe710) pushes the mouse (DAT_007d55a4 / DAT_007d55a8) less the corner and the
padding; `editbox_key` (FUN_004ff050) pushes a caret position shifted by one line height
for its Up and Down keys. Two calls read the record's first word: a null one, or one whose
control is not kind 1, runs the internal error path with the line `0x74e` or `0x74f`
(FUN_00408090, FUN_00408a60 with the name at 0x6cc837, FUN_00681e09(-1)).

    FUN_004f91c0(&{box, message})          ; focus_control_set, the box behind the record
    FUN_00502ef0(box +0x270)              ; set_font
    FUN_00403040(buf, 2, n, 0x42f530)     ; the u16 array constructor, the functor stores 0
    FUN_00526f20(dst, src, count)         ; narrow_to_wide, ret 4
    FUN_00526f70(dst, src, count)         ; the box text narrowed into the frame, ret 4
    FUN_00501a40()                       ; the current font's line height
    FUN_00501820(text)                   ; width of a whole buffer
    FUN_005017d0(text, count)            ; width of the first count units
    FUN_00526800(ptr)                    ; wide_length
    FUN_004fdcc0(box)                    ; the selection words at +0x54 / +0x58 cleared
    GetKeyState(VK_SHIFT)@0x6cc45c       ; bit 15 of the answer keeps the selection

The control's handle word at +8 must answer nonzero against both masks at 0x6ce270 and
0x6ce268, or 0 comes back. With the flag at +0x280 set the point is clamped into
[pad_l, right - pad_l - 1] and [pad_r, bottom - pad_r - 1] — the same bounds
editbox_caret_pos walks towards — and a point outside [-pad_l, right - pad_l) or
[-pad_r, bottom - pad_r) leaves the box alone. Otherwise the text at +0x5c is narrowed
into a 255 character frame buffer and walked a screen line at a time against
right - 2*pad_l, the limit the walk measures with a '_' width (0x5f) added. The line
holding y moves the caret at +0x25c to the character whose prefix width first reaches x;
`GetKeyState(VK_SHIFT)` with bit 15, or the +0x280 flag, keeps the selection: the anchor
at +0x54 takes the caret the call found and +0x58 the new one. A record whose message word
reads 0x201 sets +0x280 on the way out, and the callback at +0x34 runs with the record.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EBP
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

ADDR = 0x4FE3B0
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

ASSERT_CALLER = 0x408090
ASSERT_FAIL = 0x408A60
CRT_EXIT = 0x681E09
FOCUS_SET = 0x4F91C0                   # focus_control_set, ret 4
SET_FONT = 0x502EF0                    # set_font, thiscall
LINE_HEIGHT = 0x501A40                 # the current font's line height, no arguments
WIDE_LENGTH = 0x526800                 # wide_length, ECX the text
MEASURE_ALL = 0x501820                 # width of a whole buffer, ECX
MEASURE_SPAN = 0x5017D0                # width of the first EDX units, ECX
KEY_STATE_IAT = 0x6CC45C               # GetKeyState
MASK_ENABLED = 0x6CE270
MASK_VISIBLE = 0x6CE268

TYPE = 0x00
HANDLE = 0x08
RIGHT = 0x14
BOTTOM = 0x18
CALLBACK = 0x34
PAD_L = 0x40
PAD_R = 0x44
ANCHOR = 0x54
SEL_END = 0x58
TEXT = 0x5C
CARET = 0x25C
FONT = 0x270
FLAG = 0x280

# the frame this function carves out (SUB ESP,0x42c after the pushes)
A_BUF = -0x42C                         # 256 units of wide line buffer
B_BUF = -0x22C                         # 256 bytes of narrow line buffer
TEXT_BUF = -0x12C                      # the box text narrowed, 256 bytes
US_BUF = -0x20                         # the wide '_' buffer

TYPE_EXPECTED = 1
LINE_NULL_CELL = 0x74E
LINE_KIND = 0x74F
CLICK_MESSAGE = 0x201
VK_SHIFT = 0x10
CR, LF = 0x0D, 0x0A
UNDERSCORE = 0x5F
NARROW_MAX = 255
NONE = 0xFFFFFFFF

BOX_SIZE = 0x300
WIDTH_TABLE = 4


def s32(value):
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value & 0x8000_0000 else value


def wide(text):
    return [ord(c) for c in text]


def width_sum(chars, widths, count=None):
    """The rule of FUN_005017d0: one glyph width per unit, LF adds nothing, the count stops it."""
    total = 0
    seen = 0
    for char in chars:
        if count is not None and seen >= count:
            break
        if char != LF:
            try:
                total += widths[char]
            except KeyError:
                raise ModelFailure(f"unscripted glyph width for {char!r}") from None
        seen += 1
    return total


class ModelFailure(Exception):
    pass


class CaseFailure(Exception):
    pass


def narrow(text):
    """FUN_00526f70: the low byte of each unit, stopping at the NUL, at most 255 of them."""
    out = []
    for char in text:
        if char == 0:
            break
        out.append(char & 0xFF)
    return out[:NARROW_MAX]


class State:
    """The four box words this call can leave changed."""

    def __init__(self, case):
        self.caret = case.caret
        self.anchor = case.anchor
        self.sel_end = case.sel_end
        self.flag = case.flag280

    def view(self):
        return (s32(self.caret), s32(self.anchor), s32(self.sel_end), s32(self.flag))


class Case:
    def __init__(self, label, **kw):
        self.label = label
        self.box_null = kw.get("box_null", False)
        self.type_word = kw.get("type_word", TYPE_EXPECTED)
        self.handle = kw.get("handle", 0x11)
        self.mask_enabled = kw.get("mask_enabled", NONE)
        self.mask_visible = kw.get("mask_visible", NONE)
        self.right = kw.get("right", 40)
        self.bottom = kw.get("bottom", 30)
        self.pad_l = kw.get("pad_l", 2)
        self.pad_r = kw.get("pad_r", 3)
        self.text = kw.get("text", wide("abcde"))
        self.caret = kw.get("caret", 0)
        self.anchor = kw.get("anchor", -1)
        self.sel_end = kw.get("sel_end", -1)
        self.font = kw.get("font", 1)
        self.flag280 = kw.get("flag280", 0)
        self.message = kw.get("message", 0)
        self.x = kw.get("x", 5)
        self.y = kw.get("y", 5)
        self.line_height = kw.get("line_height", 10)
        self.key_state = kw.get("key_state", 0)
        self.has_cb = kw.get("has_cb", False)
        self.cb_result = kw.get("cb_result", 7)
        self.widths = dict(kw.get("widths", {}))
        for char in self.text:
            if char == 0:
                break
            self.widths.setdefault(char & 0xFF, 2 + char % 5)
        self.widths.setdefault(UNDERSCORE, 5)


def fixed_cases():
    c = []
    # the two guards, then the handle against the two masks
    c.append(Case("no control behind the record", box_null=True))
    c.append(Case("control is not kind 1", type_word=2))
    c.append(Case("handle not enabled", mask_enabled=0))
    c.append(Case("handle not shown", mask_visible=0))
    c.append(Case("handle zero", handle=0))
    # points outside the box: the call leaves the box alone
    c.append(Case("x below the box", x=-3))
    c.append(Case("x past the right edge", x=38))
    c.append(Case("y below the box", y=-4))
    c.append(Case("y past the bottom edge", y=27))
    c.append(Case("y against the left padding", pad_l=1, y=28))
    c.append(Case("a click message outside the box", x=-3, message=CLICK_MESSAGE))
    # the clamp that runs only with +0x280 set
    c.append(Case("clamp lifts x", flag280=1, pad_l=6, x=1,
                  text=wide("ab"), widths={0x61: 4, 0x62: 4}))
    c.append(Case("clamp lowers x", flag280=1, right=10, x=20))
    c.append(Case("clamp leaves a point inside", flag280=1, x=7, y=9))
    c.append(Case("clamp lifts y", flag280=1, pad_r=25, y=4))
    # one line, the caret search walks it
    c.append(Case("caret on the first line", text=wide("abcde"), x=5, y=5))
    c.append(Case("caret past the last glyph", text=wide("ab"), x=10, y=2,
                  widths={0x61: 1, 0x62: 1}))
    c.append(Case("caret before the first glyph", text=wide("abc"), x=-1, y=5))
    c.append(Case("caret between two glyphs", text=wide("abcd"), x=9, y=5,
                  widths={0x61: 4, 0x62: 6, 0x63: 4, 0x64: 4}))
    # more than one screen line: the walk stops at the CR LF pair
    c.append(Case("caret on the second line", text=wide("ab\r\ncd"), x=5, y=15,
                  widths={0x61: 4, 0x62: 4, 0x63: 4, 0x64: 4}))
    c.append(Case("caret on a lone CR line", text=wide("ab\rcd"), x=5, y=15,
                  widths={0x61: 4, 0x62: 4, 0x63: 4, 0x64: 4}))
    c.append(Case("an empty first line", text=wide("\rabc"), x=5, y=5,
                  widths={0x61: 4, 0x62: 4, 0x63: 4}))
    # the width limit splits a line in two
    c.append(Case("wrapped line", text=wide("aaaaa"), x=9, y=5, right=14, pad_l=2,
                  widths={0x61: 4}))
    c.append(Case("wrapped line, second half", text=wide("aaaaa"), x=9, y=15, right=14,
                  widths={0x61: 4}))
    # y outside the lines: the caret goes to the end of the text
    c.append(Case("caret not placed", text=wide("abcd"), x=5, y=100))
    c.append(Case("no line height", text=wide("abcd"), x=5, y=5, line_height=0))
    c.append(Case("empty text", text=[], caret=2))
    # the tail: the selection words
    c.append(Case("shift keeps the selection", text=wide("abcd"), x=5, y=5, caret=3,
                  key_state=0x8000))
    c.append(Case("shift with an anchor set", text=wide("abcd"), x=5, y=5, caret=3,
                  anchor=2, key_state=0x8000))
    c.append(Case("shift without a caret move", text=wide("abcd"), x=5, y=100,
                  key_state=0x8000))
    c.append(Case("the flag keeps the selection", text=wide("abcd"), x=5, y=5, caret=1,
                  flag280=1, anchor=4))
    c.append(Case("no shift clears the selection", text=wide("abcd"), x=5, y=5, caret=1,
                  anchor=4, sel_end=9))
    c.append(Case("a click message sets the flag", message=CLICK_MESSAGE))
    c.append(Case("another message leaves the flag", message=0x202))
    c.append(Case("the callback answers", has_cb=True, cb_result=11))
    c.append(Case("no callback", has_cb=False))
    # a unit above the narrow range keeps its low byte, and a long line wraps
    c.append(Case("a unit above 0xff", text=[0x141, 0x62, 0x63], caret=1,
                  widths={0x41: 4, 0x62: 4, 0x63: 4}))
    c.append(Case("a long single line", text=wide("q" * 100), x=5, y=5,
                  widths={0x71: 3}))
    return c


TOKENS = ("a", "b", "c", "\r\n", "\r")


def random_cases(rng, count):
    out = []
    for _ in range(count):
        # a bare LF stays out: the walk consumes CR pairs but not a lone LF
        text = wide("".join(rng.choice(TOKENS) for _ in range(rng.randint(0, 6))))
        widths = {UNDERSCORE: rng.randrange(1, 7)}
        for char in narrow(text):
            widths.setdefault(char, rng.randrange(1, 9))
        widest = max(widths.values())
        pad_l = rng.randrange(0, 6)
        pad_r = rng.randrange(0, 6)
        # the limit must take the '_' width, or the first line stays put
        right = 2 * pad_l + max(widest, widths[UNDERSCORE]) + rng.randrange(0, 30)
        out.append(Case(
            "random",
            type_word=1 if rng.random() < 0.9 else rng.choice((0, 2)),
            box_null=rng.random() < 0.03,
            mask_enabled=rng.choice((NONE, NONE, 0)),
            mask_visible=rng.choice((NONE, NONE, 0)),
            handle=rng.choice((0x11, 0x11, 0x21, 0)),
            right=right,
            bottom=2 * pad_r + max(widest, widths[UNDERSCORE]) + rng.randrange(0, 40),
            pad_l=pad_l,
            pad_r=pad_r,
            text=text,
            caret=rng.randint(0, 8),
            anchor=rng.choice((-1, -1, rng.randint(0, 8))),
            sel_end=rng.choice((-1, -1, rng.randint(0, 8))),
            font=rng.choice((0, 1, 2)),
            flag280=rng.choice((0, 0, 1)),
            message=rng.choice((0, 0, CLICK_MESSAGE, 0x202)),
            x=rng.randrange(-40, 60),
            y=rng.randrange(-40, 80),
            line_height=rng.choice((0, 1, 7, 10, 30)),
            key_state=rng.choice((0, 1, 0x8000, 0x8101, 0xFFFF)),
            has_cb=rng.random() < 0.3,
            cb_result=rng.randrange(0, 20),
            widths=widths,
        ))
    return out


def model_run(case, mutation=None):
    log = []
    if case.box_null:
        log.append(("Assert", LINE_NULL_CELL))
        log.append(("Abort", NONE))
        return None, None, tuple(log)
    if case.type_word != TYPE_EXPECTED:
        log.append(("Assert", LINE_KIND))
        log.append(("Abort", NONE))
        return None, None, tuple(log)
    if (case.handle & case.mask_enabled == 0 or case.handle & case.mask_visible == 0) \
            and mutation != "entry_masks_ignored":
        return 0, State(case).view(), tuple(log)

    state = State(case)
    log.append(("FocusSet",))
    x, y = case.x, case.y
    clamp = state.flag != 0
    if mutation == "clamp_gate_inverted":
        clamp = not clamp
    if clamp:
        pad_x, pad_y = case.pad_l, case.pad_r
        if mutation == "clamp_pair_swapped":
            pad_x, pad_y = pad_y, pad_x
        x = clamp_one(x, pad_x, case.right, mutation)
        y = clamp_one(y, pad_y, case.bottom, mutation)

    inside = (-case.pad_l <= x < case.right - case.pad_l
              and -case.pad_r <= y < case.bottom - case.pad_r)
    if mutation == "range_lower_dropped":
        inside = x < case.right - case.pad_l and y < case.bottom - case.pad_r
    if mutation == "range_upper_dropped":
        inside = x >= -case.pad_l and y >= -case.pad_r
    if mutation == "range_y_pad_swapped":
        inside = (-case.pad_l <= x < case.right - case.pad_l
                  and -case.pad_l <= y < case.bottom - case.pad_l)
    if not inside:
        # the bail at 0x4fe47f..0x4fe4a8 lands at 0x4fe6d6: no walk and no selection tail
        return finish(case, state, log, -1, mutation, tail=False)

    if mutation != "font_call_dropped":
        log.append(("Font", case.font))
    us = case.widths[UNDERSCORE]
    log.append(("Width", us))
    text = narrow(case.text)
    log.append(("LineHeight", case.line_height))
    limit = case.right - 2 * case.pad_l

    def span(buf, count):
        width = width_sum(buf, case.widths, count)
        log.append(("Measure", count, width))
        return width

    placed = False
    remember = -1
    acc = 0
    pos = 0
    start = 0
    height = case.line_height
    if text and text[0] != 0:
        while True:
            buf = []
            wrapped = False
            p = pos
            # the wrap test at 0x4fe5ad measures the units before the char just staged
            while True:
                char = text[p] if p < len(text) else 0
                if char == 0 or char == CR or char == LF:
                    break
                buf.append(char)
                if span(buf, len(buf) - 1) + us > limit and mutation != "width_gate_dropped":
                    wrapped = True
                    break
                nxt = text[p + 1] if p + 1 < len(text) else 0
                p += 1
                if nxt == 0:
                    break
            if acc <= y < acc + height and mutation != "line_window_dropped":
                bound = len(buf) - (1 if wrapped else 0)
                if mutation == "caret_bound_off_by_one":
                    bound += 1 if wrapped else -1
                index = 1
                if x > span(buf, 1):
                    while index <= bound:
                        index += 1
                        if x <= span(buf, index):
                            break
                remember = state.caret
                state.caret = (start + index) if mutation == "caret_index_off_by_one" \
                    else start + index - 1
                placed = True
            ended_on_cr = not wrapped and (text[p] if p < len(text) else 0) == CR
            if ended_on_cr:
                nxt = text[p + 1] if p + 1 < len(text) else 0
                p += 2 if nxt == LF else 1
            # 0x4fe65f jumps over the height store when the line does not end on a CR
            if not (ended_on_cr and mutation == "line_height_not_accumulated"):
                acc += height
            pos = p
            if pos < len(text) and text[pos] != 0:
                start = pos
                continue
            break

    if not placed and mutation != "empty_caret_skipped":
        remember = state.caret
        log.append(("WideLength", 0))
        state.caret = len(case.text)
    return finish(case, state, log, remember, mutation, tail=True)


def clamp_one(value, pad, edge, mutation):
    """The clamp at 0x4fe420: max(value, pad) at or past edge - pad - 1 takes that edge."""
    top = edge - pad - 1
    if max(value, pad) >= top and mutation != "clamp_upper_dropped":
        return top
    if value > pad:
        return value
    if mutation != "clamp_lower_dropped":
        return pad
    return value


def finish(case, state, log, remember, mutation, tail):
    """The tail at 0x4fe69b, which a point outside the box skips, then the last two stores."""
    if tail:
        log.append(("GetKeyState", VK_SHIFT, case.key_state))
        down = (case.key_state >> 15) & 1
        if mutation == "key_state_bit_zeroed":
            down = case.key_state & 1
        keep = bool(down) or (state.flag != 0 and mutation != "flag_gate_dropped")
        if keep and remember != -1:
            if state.anchor == -1 and mutation != "anchor_write_dropped":
                state.anchor = remember
            if mutation != "sel_end_write_dropped":
                state.sel_end = state.caret
        else:
            state.anchor = NONE
            state.sel_end = 0
    if case.message == CLICK_MESSAGE and mutation != "message_flag_dropped":
        state.flag = 1
    if case.has_cb and mutation != "callback_dropped":
        log.append(("Callback",))
        return case.cb_result, state.view(), tuple(log)
    return 0, state.view(), tuple(log)


class Rig:
    """Runs one case on game.exe with the font, the height and the two measures hooked."""

    def __init__(self, exe):
        self.machine = m = emu.Emu(exe)
        m.w32(MASK_ENABLED, 0)
        m.w32(MASK_VISIBLE, 0)
        self.record = m.alloc(16)
        self.box = m.alloc(BOX_SIZE + 64)
        self.callback = m.alloc(16)
        m.hook(self.callback, self.on_callback, 1)
        m.hook(ASSERT_CALLER, self.on_assert_caller, 0)
        m.hook(ASSERT_FAIL, self.on_assert_fail, 0)
        m.hook(CRT_EXIT, self.on_crt_exit, 0)
        m.hook(FOCUS_SET, self.on_focus_set, 1)
        m.hook(SET_FONT, self.on_set_font, 0)
        m.hook(LINE_HEIGHT, self.on_line_height, 0)
        m.hook(WIDE_LENGTH, self.on_wide_length, 0)
        m.hook(MEASURE_ALL, self.on_measure_all, 0)
        m.hook(MEASURE_SPAN, self.on_measure_span, 0)
        m.slots[m.r32(KEY_STATE_IAT)] = ("GetKeyState", self.on_get_key_state)
        self.log = []
        self.case = None
        self.aborted = False
        self.assert_line = None

    # --- the stand-ins: each records what the body hands over and answers per case
    def on_callback(self, e):
        if e.arg(0) != self.record:
            raise CaseFailure(f"the callback got {e.arg(0):#x}, not the record pointer {self.record:#x}")
        self.log.append(("Callback",))
        return self.case.cb_result

    def on_assert_caller(self, e):
        self.assert_line = e.arg(0)
        return 0x4FE3D0                    # the address the CALL at 0x4fe3cb left

    def on_assert_fail(self, e):
        self.log.append(("Assert", self.assert_line))
        return 0

    def on_crt_exit(self, e):
        self.log.append(("Abort", e.arg(0)))
        e.w32(e.mu.reg_read(UC_X86_REG_ESP), emu.RET_MAGIC)
        self.aborted = True
        return 0

    def on_focus_set(self, e):
        target = e.arg(0)
        if target != self.box:
            raise CaseFailure(f"focus_control_set got {target:#x}, not the box behind the record")
        self.log.append(("FocusSet",))
        return 1

    def on_set_font(self, e):
        font = s32(e.mu.reg_read(UC_X86_REG_ECX))
        if font != s32(self.case.font):
            raise CaseFailure(f"set_font got {font}, not the box's +0x270 value")
        self.log.append(("Font", self.case.font))
        return 0

    def on_line_height(self, e):
        self.log.append(("LineHeight", self.case.line_height))
        return self.case.line_height

    def on_wide_length(self, e):
        ptr = s32(e.mu.reg_read(UC_X86_REG_ECX))
        if ptr != s32(self.box + TEXT):
            raise CaseFailure(f"wide_length got {ptr:#x}, not the box text at +0x5c")
        self.log.append(("WideLength", 0))
        return len(self.case.text)

    def units(self, ptr, limit):
        out = []
        addr = s32(ptr)
        while len(out) < limit:
            char = self.machine.r16(addr)
            if char == 0:
                break
            out.append(char)
            addr += 2
        return out

    def on_measure_all(self, e):
        ptr = s32(e.mu.reg_read(UC_X86_REG_ECX))
        ebp = s32(e.mu.reg_read(UC_X86_REG_EBP))
        if ptr != s32(ebp + US_BUF):
            raise CaseFailure(f"the whole-buffer measure got {ptr:#x}, not the '_' buffer")
        chars = self.units(ptr, NARROW_MAX)
        width = width_sum(chars, self.case.widths)
        self.log.append(("Width", width))
        return width

    def on_measure_span(self, e):
        ptr = s32(e.mu.reg_read(UC_X86_REG_ECX))
        count = s32(e.mu.reg_read(UC_X86_REG_EDX))
        ebp = s32(e.mu.reg_read(UC_X86_REG_EBP))
        if ptr != s32(ebp + A_BUF):
            raise CaseFailure(f"the span measure got {ptr:#x}, not the line buffer")
        if count < 0:
            raise CaseFailure(f"the span measure got a negative count {count}")
        chars = self.units(ptr, NARROW_MAX)
        width = width_sum(chars, self.case.widths, count)
        self.log.append(("Measure", count, width))
        return width

    def on_get_key_state(self, e):
        if s32(e.arg(0)) != VK_SHIFT:
            raise CaseFailure(f"GetKeyState got {e.arg(0):#x}, not VK_SHIFT")
        self.log.append(("GetKeyState", VK_SHIFT, self.case.key_state))
        return self.case.key_state, 0

    # --- plumbing
    def plant(self):
        case = self.case
        m = self.machine
        for offset, value in ((TYPE, case.type_word), (HANDLE, case.handle),
                              (RIGHT, case.right),
                              (BOTTOM, case.bottom), (PAD_L, case.pad_l), (PAD_R, case.pad_r),
                              (ANCHOR, case.anchor), (SEL_END, case.sel_end),
                              (CARET, case.caret), (FONT, case.font), (FLAG, case.flag280),
                              (CALLBACK, self.callback if case.has_cb else 0)):
            m.w32(self.box + offset, s32(value))
        buf = b"".join(char.to_bytes(2, "little") for char in case.text) + b"\0\0"
        m.mu.mem_write(self.box + TEXT, buf + b"\0" * 8)

    def run(self, case):
        self.log = []
        self.case = case
        self.aborted = False
        self.assert_line = None
        m = self.machine
        m.w32(MASK_ENABLED, case.mask_enabled)
        m.w32(MASK_VISIBLE, case.mask_visible)
        self.plant()
        m.w32(self.record, 0 if case.box_null else self.box)
        m.w32(self.record + 4, case.message)
        ret = m.call(ADDR, self.record, case.x, case.y, limit=4_000_000)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"{case.label}: did not return")
        if not self.aborted and m.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise CaseFailure(f"{case.label}: the stack ended at "
                              f"{m.mu.reg_read(UC_X86_REG_ESP):#x}")
        if self.aborted:
            return None, None, tuple(self.log)
        state = (m.s32(self.box + CARET), m.s32(self.box + ANCHOR),
                 m.s32(self.box + SEL_END), m.s32(self.box + FLAG))
        return s32(ret), state, tuple(self.log)


def compare(rig, seed, count, mutation=None):
    cases = fixed_cases() + random_cases(random.Random(seed), count)
    for case in cases:
        try:
            got = rig.run(case)
        except CaseFailure as err:
            return f"{case.label}: rig raised {err}"
        want = model_run(case, mutation)
        if got != want:
            return f"{case.label}: got {got!r} want {want!r}"
    return None


MUTATIONS = (
    "entry_masks_ignored",
    "clamp_gate_inverted",
    "clamp_upper_dropped",
    "clamp_lower_dropped",
    "clamp_pair_swapped",
    "range_lower_dropped",
    "range_upper_dropped",
    "range_y_pad_swapped",
    "font_call_dropped",
    "width_gate_dropped",
    "line_window_dropped",
    "caret_index_off_by_one",
    "caret_bound_off_by_one",
    "line_height_not_accumulated",
    "empty_caret_skipped",
    "key_state_bit_zeroed",
    "flag_gate_dropped",
    "anchor_write_dropped",
    "sel_end_write_dropped",
    "message_flag_dropped",
    "callback_dropped",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    fixed = len(fixed_cases())
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count + fixed} cases of FUN_{ADDR:08x} (editbox_caret_at_point)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:120]}")


if __name__ == "__main__":
    main()
