# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004ff050 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python editbox_key.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004ff050

`FUN_004ff050` is the edit box's key handler (ECX = the box, EDX = the VK
code); `FUN_004f9bf0` tail-jumps to it for every key (d2win-messages.md). The
box is kind 1: its first word must be 1, its `+8` handle must be enabled and
shown under the masks at `0x6ce270` / `0x6ce268`, its text sits inline at
`+0x5c` (UTF-16LE, NUL terminated), `+0x25c` is the caret in characters,
`+0x54` / `+0x58` the selection anchor and end (0xffffffff = none) and the
style byte at `+0x260` carries bit 1 (Enter goes through) and bit 3 (Up and
Down scroll lines).

    GetKeyState(VK_SHIFT)                  ; the shift flag is bit 15 of the answer
    FUN_004fdc70(box)                      ; editbox_has_selection, EAX = the box
    FUN_004fe9f0(box)                      ; the selected span goes, ESI = the box
    FUN_004fdcc0(box)                      ; a cursor key without shift, ECX = the box
    FUN_004fdff0(box, &a, &b)              ; the selection's two pixel bounds
    FUN_00501a40()                         ; the font's line height
    FUN_004fe3b0(&{box, 0}, v, w)          ; scroll so that v..w is shown
    FUN_004fe7c0(box)                      ; the caret redraw, ESI = the box
    FUN_00526800(ptr)                      ; wide_length
    memmove@0x683840                       ; the text shifts
    FUN_004f91c0(target)                   ; focus_control_set
    FUN_004fdd00(target)                   ; the call a double click makes

Two switch tables read the key. The first (keys 0x08..0x2e, index table
0x4ff4d4, targets 0x4ff4c8) runs first: Backspace and Delete delete a
selection and set two flags, and the six cursor keys start a selection with
Shift held (anchor and end both to the caret) or drop the focus without it.
The second (keys 0x08..0x70, index table 0x4ff530, targets 0x4ff4fc) does the
work: Backspace and Delete shift the text over the caret and a CR LF pair goes
together (a selection just deleted stops them), the cursor keys move the caret
and extend the selection with Shift, Tab walks `+0x27c` (Shift) or `+0x278` to
the next enabled and shown box and focuses it, Enter calls `+0x264` with the
text, Esc calls it with 0, F1 returns 0 and anything else falls through.

The tail stores the caret, redraws it and, when a character went, calls the
filter at `+0x268` with (box, caret, &key). A non-zero answer, or the key
being Backspace or Delete, leaves the box's callback at `+0x26c` to run with 0
and returns 1; any other key the filter answered 0 returns 0. Enter, Esc, Tab
and F1 leave through their own returns.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX, UC_X86_REG_ECX,
    UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP,
)

import emu

ADDR = 0x4FF050
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

ASSERT_CALLER = 0x408090
ASSERT_FAIL = 0x408A60
CRT_EXIT = 0x681E09
HAS_SELECTION = 0x4FDC70
DELETE_SELECTION = 0x4FE9F0
LOSE_FOCUS = 0x4FDCC0
SELECTION_RANGE = 0x4FDFF0
LINE_HEIGHT = 0x501A40
SCROLL = 0x4FE3B0
CARET_SYNC = 0x4FE7C0
WIDE_LENGTH = 0x526800
MEMMOVE = 0x683840
FOCUS_SET = 0x4F91C0
CONTROL_ACTION = 0x4FDD00

KEY_STATE_IAT = 0x6CC45C
MASK_ENABLED = 0x6CE270
MASK_VISIBLE = 0x6CE268
COUNTER = 0x7D55C4

TYPE = 0x00
HANDLE = 0x08
ANCHOR = 0x54
SEL_END = 0x58
TEXT = 0x5C
CARET = 0x25C
STYLE = 0x260
ENTER_CB = 0x264
FILTER_CB = 0x268
POST_CB = 0x26C
PREV = 0x278
NEXT = 0x27C

BOX_SIZE = 0x300
BUFFER = 64              # the model's text buffer, in characters
NONE = 0xFFFFFFFF        # the selection words' "no selection" value
M32 = 0xFFFFFFFF
VK_SHIFT = 0x10

VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_DELETE = 0x2E
VK_F1 = 0x70
CR, LF = 0x0D, 0x0A


def wide(text):
    return [ord(c) for c in text]


class Case:
    def __init__(self, label, **kw):
        self.label = label
        self.box_null = kw.get("box_null", False)
        self.type_word = kw.get("type_word", 1)
        self.mask_enabled = kw.get("mask_enabled", 0xFFFFFFFF)
        self.mask_visible = kw.get("mask_visible", 0xFFFFFFFF)
        self.text = kw.get("text", wide("abc"))
        self.caret = kw.get("caret", 3)
        self.anchor = kw.get("anchor", -1)
        self.sel_end = kw.get("sel_end", -1)
        self.style = kw.get("style", 0)
        self.key = kw.get("key", VK_BACK)
        self.key_state = kw.get("key_state", 0)
        self.has_selection = kw.get("has_selection", 0)
        self.line_height = kw.get("line_height", 12)
        self.range_a = kw.get("range_a", 4)
        self.range_b = kw.get("range_b", 20)
        self.filter_result = kw.get("filter_result", 0)
        self.filter_key = kw.get("filter_key", None)
        self.enter_cb = kw.get("enter_cb", False)
        self.filter_cb = kw.get("filter_cb", False)
        self.post_cb = kw.get("post_cb", False)
        self.chain = kw.get("chain", (0x21,))
        self.main = kw.get("main", 0)

    @property
    def handle(self):
        return self.chain[self.main]


def fixed_cases():
    c = []
    c.append(Case("empty box, backspace", text=[], caret=0, key=VK_BACK, post_cb=True))
    c.append(Case("backspace at the start", text=wide("ab"), caret=0, key=VK_BACK))
    c.append(Case("backspace drops one", text=wide("abc"), caret=3, key=VK_BACK, post_cb=True))
    c.append(Case("backspace drops the pair", text=wide("ab\r\ncd"), caret=4, key=VK_BACK,
                  post_cb=True))
    c.append(Case("backspace keeps a lone cr", text=wide("ab\rcd"), caret=4, key=VK_BACK,
                  post_cb=True))
    c.append(Case("backspace after a selection", text=wide("abcd"), caret=2, anchor=1,
                  sel_end=3, has_selection=1, key=VK_BACK, filter_cb=True, post_cb=True))
    c.append(Case("backspace after an empty selection", text=wide("abcd"), caret=2, anchor=2,
                  sel_end=2, has_selection=1, key=VK_BACK, filter_cb=True, post_cb=True))
    c.append(Case("delete at the end", text=wide("abc"), caret=3, key=VK_DELETE))
    c.append(Case("delete drops one", text=wide("abc"), caret=1, key=VK_DELETE, post_cb=True))
    c.append(Case("delete drops the lf", text=wide("ab\r\ncd"), caret=2, key=VK_DELETE,
                  post_cb=True))
    c.append(Case("delete after a selection", text=wide("abcd"), caret=2, anchor=3, sel_end=1,
                  has_selection=1, key=VK_DELETE, filter_cb=True, post_cb=True))
    c.append(Case("end", text=wide("abcd"), caret=0, key=VK_END))
    c.append(Case("end with shift", text=wide("abcd"), caret=1, key=VK_END,
                  key_state=0x8101))
    c.append(Case("end on an empty text", text=[], caret=0, key=VK_END))
    c.append(Case("home", text=wide("abcd"), caret=3, key=VK_HOME))
    c.append(Case("home with shift", text=wide("abcd"), caret=3, anchor=1, key=VK_HOME,
                  key_state=0x8101))
    c.append(Case("left", text=wide("ab\rcd"), caret=4, key=VK_LEFT))
    c.append(Case("left at the start", text=wide("ab"), caret=0, key=VK_LEFT))
    c.append(Case("left skips the lf pair", text=wide("a\nb"), caret=2, key=VK_LEFT,
                  post_cb=True))
    c.append(Case("left skips the lf pair with shift", text=wide("a\nb"), caret=2,
                  anchor=1, key=VK_LEFT, key_state=0x8101))
    c.append(Case("left with shift", text=wide("abcd"), caret=3, anchor=1, key=VK_LEFT,
                  key_state=0x8101))
    c.append(Case("left with shift, no anchor", text=wide("abcd"), caret=3, key=VK_LEFT,
                  key_state=0x8101))
    c.append(Case("right", text=wide("ab\r\ncd"), caret=2, key=VK_RIGHT))
    c.append(Case("right at the end", text=wide("ab"), caret=2, key=VK_RIGHT))
    c.append(Case("right with shift", text=wide("abcd"), caret=0, anchor=0, key=VK_RIGHT,
                  key_state=0x8101))
    c.append(Case("up without the line bit", text=wide("abcd"), caret=2, key=VK_UP))
    c.append(Case("up with the line bit", text=wide("abcd"), caret=2, key=VK_UP, style=8))
    c.append(Case("up with shift and the line bit", text=wide("abcd"), caret=2, key=VK_UP,
                  style=8, key_state=0x8101))
    c.append(Case("down without the line bit", text=wide("abcd"), caret=1, key=VK_DOWN))
    c.append(Case("down with the line bit", text=wide("abcd"), caret=1, key=VK_DOWN, style=8))
    c.append(Case("down with shift and the line bit", text=wide("abcd"), caret=1, key=VK_DOWN,
                  style=8, anchor=2, key_state=0x8101))
    c.append(Case("tab forward", text=wide("ab"), key=VK_TAB, key_state=0x8101,
                  chain=(0x21, 0x22, 0x24)))
    c.append(Case("tab forward skips", text=wide("ab"), key=VK_TAB, key_state=0x8101,
                  mask_enabled=0x26, mask_visible=0x26, chain=(0x21, 0x22, 0x24), main=1))
    c.append(Case("tab backward with no box", text=wide("ab"), key=VK_TAB,
                  chain=(0x21, 0x22)))
    c.append(Case("tab backward", text=wide("ab"), key=VK_TAB, chain=(0x22, 0x21, 0x24),
                  main=1))
    c.append(Case("tab walks to the end", text=wide("ab"), key=VK_TAB, key_state=0x8000,
                  mask_enabled=0x01, mask_visible=0x01, chain=(0x01, 0x02, 0x04)))
    c.append(Case("tab backward walks to the end", text=wide("ab"), key=VK_TAB,
                  mask_enabled=0x04, mask_visible=0x04, chain=(0x01, 0x02, 0x04),
                  main=2))
    c.append(Case("enter with the callback", text=wide("ab"), key=VK_RETURN, enter_cb=True,
                  post_cb=True))
    c.append(Case("enter with style bit", text=wide("ab"), key=VK_RETURN, style=2,
                  enter_cb=True, post_cb=True))
    c.append(Case("enter with no callback", text=wide("ab"), key=VK_RETURN, post_cb=True))
    c.append(Case("esc with the callback", text=wide("ab"), key=VK_ESCAPE, enter_cb=True))
    c.append(Case("esc with no callback", text=wide("ab"), key=VK_ESCAPE, post_cb=True))
    c.append(Case("f1", text=wide("ab"), key=VK_F1, post_cb=True))
    c.append(Case("a plain key", text=wide("ab"), caret=1, key=0x41, post_cb=True))
    c.append(Case("a plain key refused", text=wide("ab"), caret=1, key=0x41, filter_cb=True,
                  filter_result=1, post_cb=True))
    c.append(Case("a plain key answered", text=wide("ab"), caret=1, key=0x41, filter_cb=True,
                  post_cb=True))
    c.append(Case("backspace answered by the filter", text=wide("abc"), caret=2, key=VK_BACK,
                  filter_cb=True, post_cb=True))
    c.append(Case("backspace rewritten by the filter", text=wide("abc"), caret=2,
                  key=VK_BACK, filter_cb=True, filter_key=0x41, post_cb=True))
    c.append(Case("backspace kept by the filter", text=wide("abc"), caret=2,
                  key=VK_BACK, filter_cb=True, filter_key=VK_BACK, post_cb=True))
    c.append(Case("delete rewritten and accepted", text=wide("abc"), caret=1,
                  key=VK_DELETE, filter_cb=True, filter_result=1, filter_key=0x41,
                  post_cb=True))
    c.append(Case("outside the tables", text=wide("ab"), caret=1, key=0x71))
    c.append(Case("below the tables", text=wide("ab"), caret=1, key=0x07))
    c.append(Case("not enabled", text=wide("ab"), key=VK_BACK, mask_visible=0x20))
    c.append(Case("not shown", text=wide("ab"), key=VK_BACK, mask_enabled=0x20))
    c.append(Case("wrong kind", text=wide("ab"), key=VK_BACK, type_word=2))
    c.append(Case("no box", key=VK_BACK, box_null=True))
    return c


ALPHABET = "ab\r\n"
KEYS = (VK_BACK, VK_TAB, VK_RETURN, VK_ESCAPE, VK_END, VK_HOME, VK_LEFT, VK_UP, VK_RIGHT,
        VK_DOWN, VK_DELETE, VK_F1, 0x20, 0x41, 0x71, 0x07, 0xFF)
KEY_STATES = (0, 1, 0x0100, 0x0101, 0x8000, 0x8101, 0xFFFF)


def random_cases(rng, count):
    out = []
    for _ in range(count):
        text = wide("".join(rng.choice(ALPHABET) for _ in range(rng.randint(0, 7))))
        chain = tuple(1 << (i + 1) for i in range(rng.randint(1, 4)))
        out.append(Case(
            "random",
            type_word=1 if rng.random() < 0.9 else rng.choice((0, 2)),
            box_null=rng.random() < 0.03,
            mask_enabled=rng.choice((0xFFFFFFFF, 0x0A, 0x0C, 0x21)),
            mask_visible=rng.choice((0xFFFFFFFF, 0x0A, 0x0C, 0x21)),
            text=text,
            caret=rng.randint(0, len(text)),
            anchor=rng.choice((-1, -1, rng.randint(0, len(text)))),
            sel_end=rng.choice((-1, -1, rng.randint(0, len(text)))),
            style=rng.choice((0, 2, 8, 10, 1)),
            key=rng.choice(KEYS),
            key_state=rng.choice(KEY_STATES),
            has_selection=rng.choice((0, 0, 1)),
            line_height=rng.choice((0, 7, 12, 30)),
            range_a=rng.randint(0, 40),
            range_b=rng.randint(0, 40),
            filter_result=rng.choice((0, 0, 1)),
            enter_cb=rng.random() < 0.6,
            filter_cb=rng.random() < 0.5,
            post_cb=rng.random() < 0.6,
            chain=chain,
            main=rng.randint(0, len(chain) - 1),
        ))
    return out


def memmove(buf, dst, src, count):
    chunk = buf[src:src + count]
    for k in range(count):
        buf[dst + k] = chunk[k]


class State:
    def __init__(self, case):
        self.buf = [0] * BUFFER
        for i, ch in enumerate(case.text):
            self.buf[i] = ch
        self.caret = case.caret
        self.anchor = case.anchor & NONE
        self.sel_end = case.sel_end & NONE
        self.style = case.style

    def length(self):
        n = 0
        while self.buf[n]:
            n += 1
        return n

    def length_from(self, index):
        n = index
        while self.buf[n]:
            n += 1
        return n - index

    def drop_selection(self):
        lo, hi = min(self.anchor, self.sel_end), max(self.anchor, self.sel_end)
        if 0 <= lo < hi <= self.length():
            del self.buf[lo:hi]
            self.caret = lo
        self.anchor = NONE
        self.sel_end = NONE

    def view(self):
        return (self.caret, self.anchor, self.sel_end, self.style,
                tuple(self.buf[:self.length()]))


def model_run(case, mutation=None):
    log = []
    if case.box_null:
        log.append(("Assert", 0x300))
        log.append(("Abort", NONE))
        return None, None, tuple(log)
    if case.type_word != 1:
        log.append(("Assert", 0x302))
        log.append(("Abort", NONE))
        return None, None, tuple(log)
    if (case.mask_enabled & case.handle == 0 or case.mask_visible & case.handle == 0) \
            and mutation != "entry_masks_ignored":
        return 0, State(case).view(), tuple(log)

    s = State(case)
    log.append(("GetKeyState", VK_SHIFT, case.key_state))
    shift = (case.key_state >> 15) & 1
    if mutation == "shift_bit_zero":
        shift = case.key_state & 1
    p = s.caret
    flag_a = False
    flag_b = False
    key = case.key

    if 0x08 <= key <= 0x2E:
        if key in (VK_BACK, VK_DELETE):
            log.append(("HasSelection", case.main))
            if case.has_selection:
                log.append(("DeleteSelection", case.main))
                s.drop_selection()
                if mutation != "selection_delete_flag_lost":
                    flag_a = True
                flag_b = True
                p = s.caret
        elif 0x23 <= key <= 0x28:
            if shift == 0:
                log.append(("LoseFocus", case.main))
            elif s.anchor == NONE:
                s.anchor = s.caret
                s.sel_end = s.caret

    if 0x08 <= key <= 0x70:
        if key == VK_BACK:
            if p > 0 and not (flag_b and mutation != "selection_guard_dropped"):
                size = s.length_from(p) + 1
                log.append(("WideLength", p))
                log.append(("Memmove", p - 1, p, size * 2))
                memmove(s.buf, p - 1, p, size)
                p -= 1
                if p > 0:
                    at = p - 1 if mutation != "backspace_cr_offset_wrong" else p - 2
                    if s.buf[at] == CR:
                        if mutation != "backspace_cr_kept":
                            log.append(("Memmove", p - 1, p, size * 2))
                            memmove(s.buf, p - 1, p, size)
                            p -= 1
                flag_a = True
        elif key == VK_DELETE:
            if s.buf[p] and not (flag_b and mutation != "selection_guard_dropped"):
                size = s.length_from(p + 1) + 1
                log.append(("WideLength", p + 1))
                log.append(("Memmove", p, p + 1, size * 2))
                memmove(s.buf, p, p + 1, size)
                if s.buf[p] == LF and mutation != "delete_lf_check_dropped":
                    rest = size if mutation == "delete_lf_size_wrong" else size - 1
                    log.append(("Memmove", p, p + 1, rest * 2))
                    memmove(s.buf, p, p + 1, rest)
                flag_a = True
        elif key == VK_END:
            if s.buf[p]:
                while True:
                    p += 1
                    if not s.buf[p]:
                        break
                    if mutation == "end_stops_early":
                        break
            if shift:
                s.sel_end = p
        elif key == VK_HOME:
            p = 0
            if shift and mutation != "home_selection_kept":
                s.sel_end = 0
        elif key == VK_LEFT:
            p -= 1
            if p >= 0 and s.buf[p] == LF and mutation != "left_lf_skip_dropped":
                p -= 1
            if p < 0:
                p = 0
                if mutation == "left_clamp_dropped":
                    p = -1
            elif shift and s.anchor != NONE:
                s.sel_end = p
        elif key == VK_RIGHT:
            if s.buf[p] or mutation == "right_end_guard_dropped":
                nxt = s.buf[p + 1]
                p += 1
                if nxt == LF and mutation != "right_lf_skip_dropped":
                    p += 1
                if shift and s.anchor != NONE:
                    s.sel_end = p
        elif key == VK_UP:
            if s.style & 8 or mutation == "up_line_bit_ignored":
                log.append(("SelectionRange", case.range_a, case.range_b))
                log.append(("LineHeight", case.line_height))
                height = 0 if mutation == "line_height_dropped" else case.line_height
                second = case.range_a
                third = case.range_b - height
                if mutation == "up_scroll_args_swapped":
                    second, third = third, second
                log.append(("Scroll", case.main, 0, second & M32, third & M32))
                p = s.caret
            else:
                p = 0
                if shift and mutation != "home_selection_kept":
                    s.sel_end = 0
        elif key == VK_DOWN:
            if s.style & 8 or mutation == "down_line_bit_ignored":
                log.append(("SelectionRange", case.range_a, case.range_b))
                log.append(("LineHeight", case.line_height))
                height = 0 if mutation == "line_height_dropped" else case.line_height
                second = case.range_a
                third = case.range_b + height
                if mutation == "down_scroll_args_swapped":
                    second, third = third, second
                log.append(("Scroll", case.main, 0, second & M32, third & M32))
                p = s.caret
            else:
                if s.buf[p]:
                    while True:
                        p += 1
                        if not s.buf[p]:
                            break
                if shift:
                    s.sel_end = p
        elif key == VK_RETURN:
            if case.enter_cb:
                log.append(("EnterCb", "text", 1))
                if s.style & 2 or mutation == "enter_style_bit_ignored":
                    p = s.caret
                else:
                    return 1, s.view(), tuple(log)
        elif key == VK_ESCAPE:
            if case.enter_cb:
                log.append(("EnterCb", "null" if mutation != "esc_passes_text" else "text", 1))
            return 1, s.view(), tuple(log)
        elif key == VK_TAB:
            log.append(("GetKeyState", VK_SHIFT, case.key_state))
            forward = shift == 1
            if mutation == "tab_direction_swapped":
                forward = not forward
            target = chain_target(case, forward)
            if target == "edge":
                return 1, s.view(), tuple(log)
            if mutation == "tab_chain_walk_dropped":
                target = None
            if target is None:
                if mutation != "tab_null_focus_dropped":
                    log.append(("FocusSet", "null"))
                    log.append(("ControlAction", "null"))
            else:
                log.append(("FocusSet", target))
                log.append(("ControlAction", target))
            return 1, s.view(), tuple(log)
        elif key == VK_F1:
            return (1 if mutation == "f1_returns_one" else 0), s.view(), tuple(log)

    s.caret = p
    if mutation != "caret_sync_dropped":
        log.append(("CaretSync", case.main))
    if flag_a:
        if case.filter_cb and mutation != "filter_call_skipped":
            after = key if case.filter_key is None else case.filter_key
            log.append(("Filter", s.caret, key, after))
            result = 0 if mutation == "filter_result_ignored" else case.filter_result
            exempt = after & 0xFF in (VK_BACK, VK_DELETE)
            if mutation == "backspace_key_exempt_dropped":
                exempt = False
            if result == 0 and not exempt:
                return 0, s.view(), tuple(log)
    if case.post_cb and mutation != "post_call_dropped":
        log.append(("Post", 0))
    return 1, s.view(), tuple(log)


def chain_target(case, forward):
    """The Tab walk: "edge" when the neighbour is null, the index of the first
    enabled and shown box, and None when the chain runs out first."""
    index = case.main + (1 if forward else -1)
    if not 0 <= index < len(case.chain):
        return "edge"
    step = 1 if forward else -1
    while True:
        handle = case.chain[index]
        if case.mask_enabled & handle and case.mask_visible & handle:
            return index
        index += step
        if not 0 <= index < len(case.chain):
            return None


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        m = self.machine
        m.w32(MASK_ENABLED, 0)
        m.w32(MASK_VISIBLE, 0)
        m.w32(COUNTER, 0)
        self.cb_enter = m.alloc(16)
        self.cb_filter = m.alloc(16)
        self.cb_post = m.alloc(16)
        m.hook(self.cb_enter, self.on_enter, 1)
        m.hook(self.cb_filter, self.on_filter, 3)
        m.hook(self.cb_post, self.on_post, 1)
        m.hook(ASSERT_CALLER, self.on_assert_caller, 0)
        m.hook(ASSERT_FAIL, self.on_assert_fail, 0)
        m.hook(CRT_EXIT, self.on_crt_exit, 0)
        m.hook(HAS_SELECTION, self.on_has_selection, 0)
        m.hook(DELETE_SELECTION, self.on_delete_selection, 0)
        m.hook(LOSE_FOCUS, self.on_lose_focus, 0)
        m.hook(SELECTION_RANGE, self.on_selection_range, 2)
        m.hook(LINE_HEIGHT, self.on_line_height, 0)
        m.hook(SCROLL, self.on_scroll, 3)
        m.hook(CARET_SYNC, self.on_caret_sync, 0)
        m.hook(WIDE_LENGTH, self.on_wide_length, 0)
        m.hook(MEMMOVE, self.on_memmove, 3)
        m.hook(FOCUS_SET, self.on_focus_set, 1)
        m.hook(CONTROL_ACTION, self.on_control_action, 0)
        m.slots[m.r32(KEY_STATE_IAT)] = ("GetKeyState", self.on_get_key_state)
        self.log = []
        self.boxes = {}
        self.by_addr = {}
        self.main = 0
        self.case = None
        self.aborted = False
        self.assert_line = None

    def label(self, addr):
        return self.by_addr[addr]

    def on_get_key_state(self, e):
        self.log.append(("GetKeyState", e.arg(0), self.case.key_state))
        return self.case.key_state, 1

    def on_assert_caller(self, e):
        self.assert_line = e.arg(0)
        return 0x4FF06A

    def on_assert_fail(self, e):
        self.log.append(("Assert", self.assert_line))
        return 0

    def on_crt_exit(self, e):
        self.log.append(("Abort", e.arg(0)))
        e.w32(e.mu.reg_read(UC_X86_REG_ESP), emu.RET_MAGIC)
        self.aborted = True
        return 0

    def on_has_selection(self, e):
        self.log.append(("HasSelection", self.label(e.mu.reg_read(UC_X86_REG_EAX))))
        return self.case.has_selection

    def on_delete_selection(self, e):
        self.log.append(("DeleteSelection", self.label(e.mu.reg_read(UC_X86_REG_ESI))))
        anchor = self.machine.r32(self.main + ANCHOR)
        end = self.machine.r32(self.main + SEL_END)
        lo, hi = min(anchor, end), max(anchor, end)
        if 0 <= lo < hi <= self.length():
            buf = self.read_text()
            del buf[lo:hi]
            self.write_text(buf)
            self.machine.w32(self.main + CARET, lo)
        self.machine.w32(self.main + ANCHOR, NONE)
        self.machine.w32(self.main + SEL_END, NONE)
        return 0

    def on_lose_focus(self, e):
        self.log.append(("LoseFocus", self.label(e.mu.reg_read(UC_X86_REG_ECX))))
        return 0

    def on_selection_range(self, e):
        self.machine.w32(e.arg(0), self.case.range_a)
        self.machine.w32(e.arg(1), self.case.range_b)
        self.log.append(("SelectionRange", self.case.range_a, self.case.range_b))
        return 0

    def on_line_height(self, e):
        self.log.append(("LineHeight", self.case.line_height))
        return self.case.line_height

    def on_scroll(self, e):
        record = e.arg(0)
        self.log.append(("Scroll", self.label(self.machine.r32(record)),
                         self.machine.r32(record + 4), e.arg(1) & M32, e.arg(2) & M32))
        return 0

    def on_caret_sync(self, e):
        self.log.append(("CaretSync", self.label(e.mu.reg_read(UC_X86_REG_ESI))))
        return 0

    def on_wide_length(self, e):
        ptr = e.mu.reg_read(UC_X86_REG_ECX)
        self.log.append(("WideLength", (ptr - self.main - TEXT) // 2))
        return self.length_from((ptr - self.main - TEXT) // 2)

    def on_memmove(self, e):
        dst, src, count = e.arg(0), e.arg(1), e.arg(2)
        self.machine.mu.mem_write(dst, self.machine.read(src, count))
        self.log.append(("Memmove", (dst - self.main - TEXT) // 2,
                         (src - self.main - TEXT) // 2, count))
        return dst

    def on_focus_set(self, e):
        target = e.arg(0)
        self.log.append(("FocusSet", "null" if not target else self.label(target)))
        return 0

    def on_control_action(self, e):
        target = e.mu.reg_read(UC_X86_REG_ECX)
        self.log.append(("ControlAction", "null" if not target else self.label(target)))
        return 0

    def on_enter(self, e):
        arg0 = e.arg(0)
        if arg0 == self.main + TEXT:
            what = "text"
        elif arg0 == 0:
            what = "null"
        else:
            what = f"other:{arg0:#x}"
        self.log.append(("EnterCb", what, self.machine.r32(COUNTER)))
        return 0

    def on_filter(self, e):
        before = self.machine.read(e.arg(2), 1)[0]
        if self.case.filter_key is not None:
            self.machine.w32(e.arg(2), self.case.filter_key)
        self.log.append(("Filter", e.arg(1), before, self.machine.read(e.arg(2), 1)[0]))
        return self.case.filter_result

    def on_post(self, e):
        self.log.append(("Post", e.arg(0)))
        return 0

    def length(self):
        return self.length_from(0)

    def length_from(self, index):
        n = index
        while self.machine.r16(self.main + TEXT + 2 * n):
            n += 1
        return n - index

    def read_text(self):
        return [self.machine.r16(self.main + TEXT + 2 * i) for i in range(self.length())]

    def write_text(self, chars):
        buf = [0] * BUFFER
        for i, ch in enumerate(chars):
            buf[i] = ch
        self.machine.mu.mem_write(self.main + TEXT,
                                  b"".join(ch.to_bytes(2, "little") for ch in buf))

    def run(self, case):
        self.log = []
        self.case = case
        self.aborted = False
        self.assert_line = None
        m = self.machine
        m.w32(MASK_ENABLED, case.mask_enabled)
        m.w32(MASK_VISIBLE, case.mask_visible)
        m.w32(COUNTER, 0)
        self.boxes = {}
        self.by_addr = {}
        for index in range(len(case.chain)):
            box = m.alloc(BOX_SIZE + 64)
            self.boxes[index] = box
            self.by_addr[box] = index
            m.w32(box + TYPE, 1)
            m.w32(box + HANDLE, case.chain[index])
        for index, box in self.boxes.items():
            m.w32(box + PREV, 0 if index == 0 else self.boxes[index - 1])
            m.w32(box + NEXT, 0 if index == len(case.chain) - 1 else self.boxes[index + 1])
        self.main = self.boxes[case.main]
        main = self.main
        m.w32(main + TYPE, case.type_word)
        m.w32(main + CARET, case.caret)
        m.w32(main + ANCHOR, case.anchor & NONE)
        m.w32(main + SEL_END, case.sel_end & NONE)
        m.w32(main + STYLE, case.style)
        m.w32(main + ENTER_CB, self.cb_enter if case.enter_cb else 0)
        m.w32(main + FILTER_CB, self.cb_filter if case.filter_cb else 0)
        m.w32(main + POST_CB, self.cb_post if case.post_cb else 0)
        self.write_text(case.text)
        ret = m.call(ADDR, ecx=0 if case.box_null else main, edx=case.key, limit=400_000)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_004ff050 did not return ({case.label})")
        base = emu.STACK + emu.STACK_SIZE - 0x1000
        if not self.aborted and m.mu.reg_read(UC_X86_REG_ESP) != base:
            raise SystemExit(f"FUN_004ff050 left the stack dirty: "
                             f"{m.mu.reg_read(UC_X86_REG_ESP):#x} (want {base:#x})")
        if self.aborted:
            return None, None, tuple(self.log)
        state = (m.r32(main + CARET), m.r32(main + ANCHOR), m.r32(main + SEL_END),
                 m.r32(main + STYLE), tuple(self.read_text()))
        return ret, state, tuple(self.log)


def compare(rig, seed, count, mutation=None):
    cases = fixed_cases() + random_cases(random.Random(seed), count)
    for case in cases:
        got = rig.run(case)
        want = model_run(case, mutation)
        if got != want:
            return f"{case.label} seed {seed}: got {got!r} want {want!r}"
    return None


MUTATIONS = (
    "entry_masks_ignored",
    "shift_bit_zero",
    "selection_delete_flag_lost",
    "selection_guard_dropped",
    "backspace_cr_offset_wrong",
    "backspace_cr_kept",
    "delete_lf_check_dropped",
    "delete_lf_size_wrong",
    "end_stops_early",
    "home_selection_kept",
    "left_clamp_dropped",
    "left_lf_skip_dropped",
    "right_lf_skip_dropped",
    "right_end_guard_dropped",
    "up_line_bit_ignored",
    "down_line_bit_ignored",
    "up_scroll_args_swapped",
    "down_scroll_args_swapped",
    "line_height_dropped",
    "enter_style_bit_ignored",
    "esc_passes_text",
    "tab_direction_swapped",
    "tab_chain_walk_dropped",
    "tab_null_focus_dropped",
    "f1_returns_one",
    "filter_call_skipped",
    "filter_result_ignored",
    "backspace_key_exempt_dropped",
    "caret_sync_dropped",
    "post_call_dropped",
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
    print(f"ok: {max(args.count, fixed)} cases of FUN_004ff050 (editbox_key)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()