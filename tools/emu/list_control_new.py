# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x5075e0 list control builder of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python list_control_new.py --exe /path/to/game.exe
--mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005075e0

`FUN_005075e0` (521 bytes, 0x5075e0..0x5077e8, `RET 0x10`) builds the kind-7
control that `D2WinList.cpp` serves. `FUN_004f93c0`, the record processor of
char-create-table.md, reaches it from the kind-7 arm at 0x4f9504 with a
0x30-byte descriptor:

    004f9504  MOV ECX,dword ptr [EAX + 0x28]   ; PUSH  -> [EBP+0x14] the style
    004f9507  MOV EDX,dword ptr [EAX + 0x24]   ; PUSH  -> [EBP+0x10] the rows
    004f950b  MOV ECX,dword ptr [EAX + 0x10]   ; PUSH  -> [EBP+0xc]  the height
    004f950f  MOV EDX,dword ptr [EAX + 0xc]    ; PUSH  -> [EBP+8]    the width
    004f9513  MOV ECX,dword ptr [EAX + 0x4]    ; ECX
    004f9517  MOV EDX,dword ptr [EAX + 0x8]    ; EDX
    004f951a  CALL 0x005075e0

so ECX is descriptor + 4, EDX descriptor + 8, and the four stack words are the
width (+0xc), the height (+0x10), the row array (+0x24) and the style (+0x28).

The body, in order:

    005075ef  PUSH 0x2e                        ; D2WinList.cpp line 0x2e
    005075f1  MOV EDX,0x6dd05c                 ; ".\\Src\\D2WinList.cpp"
    005075f6  LEA ECX,[EBX + 0x6c]             ; the record's size
    005075f9  CALL 0x0040b380                  ; the debug allocator -> ESI
    00507604  CALL 0x00681ef0                  ; memset(ESI, 0, 0x6c)
    0050760f  MOV dword ptr [ESI],0x7          ; the kind
    00507615  MOV EAX,[0x006ce268]             ; the two style globals
    0050761a  OR dword ptr [ESI + 0x8],EAX
    00507620  OR EAX,dword ptr [0x006ce270]
    00507629  MOV dword ptr [ESI + 0x8],EAX
    0050763e  MOV dword ptr [ESI + 0x1c],0x507160   ; the draw slot
    00507645  MOV dword ptr [ESI + 0x24],0x5072f0   ; list_click
    0050764f  MOV dword ptr [ESI + 0x2c],0x5073b0   ; list_key
    00507656  MOV dword ptr [ESI + 0x30],0x507420   ; list_message
    00507669  MOV ECX,dword ptr [EDI]          ; the style's first word
    0050766b  MOV dword ptr [ESI + 0x40],ECX   ; the font id
    0050766e  MOV ECX,dword ptr [ECX*0x4 + 0x6dd024]
    00507678  MOV dword ptr [ESI + 0x44],ECX   ; that font's line height
    00507682  SAR ECX,0x2                      ; the quarter = height >> 2
    00507685  MOV EDX,ECX                      ; EDX takes the quarter
    00507687  MOV dword ptr [ESI + 0x48],ECX   ; +0x48 = the quarter
    0050768a  MOV ECX,dword ptr [ESI + 0x44]   ; ECX = the line height h
    0050768d  LEA ECX,[ECX + EDX*0x2]          ; divisor = h + 2 * quarter
    00507690  CDQ                              ; EAX is still the height word
    00507691  IDIV ECX
    005076a6  SUB EAX,0x1
    005076a9  MOV dword ptr [ESI + 0x58],EAX
    005076ac  MOV ECX,dword ptr [EDI]
    005076ae  CALL 0x00502ef0                  ; set_font(the font id)

The divisor is the line height of the style's font (`[ESI+0x44]`, reloaded into
ECX at 0x50768a) plus twice its quarter (copied to EDX at 0x507685 and shifted
twice at 0x50768d: `h + 2 * (h >> 2)`, 44 for font 2's 30), and
the dividend is the height word from `[EBP+0xc]`: EAX survives the field stores
untouched, so +0x58 holds that height divided by the span, less one. The table
at 0x6dd024 holds 8, 0x10, 0x1e and 0x2a for fonts 0..3 and zeros after that,
so a font id of 4 or more would divide by zero; the cases stay inside 0..3.

The row loop runs when the row array is not null. Each 0x10-byte entry gives a
string id (the word at +0, zero ending the list), a key byte (+4), a message
value (+8) and a callback (+0xc):

    005076cc  MOV ECX,0x224                    ; the row record's size
    005076d1  CALL 0x0040b380                  ; line 0x56 -> EDI
    005076d9  MOV CX,word ptr [EDX + -0x4]     ; the entry's string id
    005076df  CALL 0x00524a30                  ; the string behind that id
    005076e9  CALL 0x00526800                  ; wide_length
    005076ee  CMP EAX,0x100                    ; 0x100 units is the limit
    005076f3  JGE 0x005077cd                   ; the internal-error path
    005076fe  CALL 0x005267e0                  ; wide_copy(record, string)
    0050770d  CALL 0x00502520                  ; the splitter, two out words
    00507715  ADD EAX,0x8                      ; the first out word plus eight
    00507720  MOV dword ptr [ESI + 0x60],EAX   ; the widest row so far
    00507726  MOV dword ptr [EDI + 0x200],EAX
    0050772f  MOV dword ptr [EDI + 0x204],EDX  ; the callback
    0050774f  MOV byte ptr [EDI + 0x218],AL    ; the key, one byte
    00507758  MOV dword ptr [EDI + 0x21c],EDX  ; the message value
    00507799  ADD dword ptr [ESI + 0x50],0x1   ; the row count
    0050779d  ADD ECX,0x10                     ; the next entry

The record joins the chain at `[ESI+0x64]` through the link at +0x220, at the
tail while the chain has a last node. The epilogue restores font 1, copies the
chain head to +0x68 (the selected row that list_click and list_message read)
and hands the record to `FUN_004f9210`, the control-list push, then answers the
record.

The only contact with the CRT is the length gate's fatal tail at 0x5077cd
(`PUSH 0x58`, `FUN_00408090`, `FUN_00408a60` with the source string at
0x6cc837, `FUN_00681e09(-1)`); two cases plant a 0x100-unit string and trap it.
The allocator, the font setter, the string resolver and the splitter are
stand-ins that record what they are handed. `FUN_00681ef0` (memset), the
`FUN_00526800`/`FUN_005267e0` pair and `FUN_004f9210` run as game.exe wrote
them, so the zeroing, the copy and the control-list push are real code here.

## The oracle

`Rig` runs one case on game.exe with the four stand-ins installed and the rest
real. `model` is the same reading in Python: the event list (allocator calls,
font ids, string ids, splitter answers) and the answer (the 0x6c control block,
each row record's text and field block, the chain, the control list and the
returned pointer). `verify` compares them; the mutation loop replays the fixed
cases with a claim planted in the model and requires a difference.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5075E0
NAME = "list_control_new"

ALLOC = 0x40B380           # ECX size, EDX the source string, line and a zero
ASSERT_LINE = 0x408090     # the fatal tail's first call, answers its line
FATAL_REPORT = 0x408A60    # the fatal tail's report
CRT_EXIT = 0x681E09        # the fatal tail's exit(-1)
SET_FONT = 0x502EF0        # ECX the font id
STR_RESOLVE = 0x524A30     # ECX the string id, answers a wide string
SPLIT = 0x502520           # ECX the string, EDX out a, one stack word out b

CONTROL_SIZE = 0x6C
ROW_SIZE = 0x224
ROW_FIELDS = 0x200         # the row's field block starts here
ROW_LINK = 0x220
MAX_TEXT = 0x100           # wide_length at or past this is the fatal tail
MAX_ROWS = 6
ENTRY_STRIDE = 0x10
CALL_LIMIT = 400_000
FILL = 0xAAAAAAAA          # what the control buffer holds before the memset

SOURCE_NAME = 0x6DD05C     # ".\Src\D2WinList.cpp"
LINE_CONTROL = 0x2E
LINE_ROW = 0x56
FONT_TABLE = 0x6DD024      # the line height per font id: 8, 0x10, 0x1e, 0x2a
FLAG_A = 0x6CE268          # ORed into the control's style word
FLAG_B = 0x6CE270
LIST_HEAD = 0x7D55BC       # FUN_004f9210's list, next at +0x3c
LIST_NEXT = 0x3C

DRAW = 0x507160            # the draw slot the builder installs
SLOT_CLICK = 0x5072F0      # list_click (frontier-ring.md)
SLOT_KEY = 0x5073B0        # list_key
SLOT_MESSAGE = 0x507420    # list_message
KIND = 7

CTL_KIND = 0x00
CTL_STYLE = 0x08
CTL_PARENT = 0x0C
CTL_BOX = 0x10
CTL_WIDTH = 0x14
CTL_HEIGHT = 0x18
CTL_DRAW = 0x1C
CTL_CLICK = 0x24
CTL_KEY = 0x2C
CTL_MESSAGE = 0x30
CTL_FONT = 0x40
CTL_LINE = 0x44
CTL_QUARTER = 0x48
CTL_COUNT = 0x50
CTL_SENTINEL = 0x54
CTL_STEP = 0x58
CTL_SPAN = 0x60
CTL_HEAD = 0x64
CTL_SELECTED = 0x68
# the dwords the builder leaves to the memset
CLEAR = (0x04, 0x20, 0x38)
# the dwords the builder stores as zero of its own accord
ZEROED = (0x28, 0x34, 0x3C, 0x4C, 0x5C)


def _u32(value):
    return value & 0xFFFFFFFF


def _signed(value):
    value = _u32(value)
    return value - 0x100000000 if value >= 0x80000000 else value


def _reg(e, name):
    constant = {"ECX": UC_X86_REG_ECX, "EDX": UC_X86_REG_EDX,
                "ESP": UC_X86_REG_ESP}[name]
    return _u32(e.mu.reg_read(constant))


def _div(dividend, divisor):
    """x86 IDIV: truncation towards zero."""
    sign = -1 if (dividend < 0) != (divisor < 0) else 1
    return sign * (abs(dividend) // abs(divisor))


class FatalAssertPath(Exception):
    """The length gate's fatal tail reached FUN_00681e09."""


class CaseFailure(Exception):
    """One case that does not match the model."""


def row(sid, key=0x41, value=0x2000, ident=0x3000, text=(0x61, 0x62),
        split=(0x30, 0x07), key_pad=0):
    """One 0x10-byte descriptor entry: the id word, the key dword, the value
    and the callback. key_pad fills the entry's upper key bytes, which the
    builder drops."""
    return {"sid": sid, "key": _u32(key | (key_pad << 8)), "value": _u32(value),
            "ident": _u32(ident), "text": tuple(text), "split": split}


class Rig:
    """One emulator for many runs; the allocator, the font setter, the string
    resolver and the splitter are the oracle's, the rest is game.exe."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.ctl = machine.alloc(0x100)
        self.row_buf = [machine.alloc(ROW_SIZE + 0x20) for _ in range(MAX_ROWS)]
        self.text_buf = [machine.alloc(0x300) for _ in range(MAX_ROWS)]
        self.entries = machine.alloc(ENTRY_STRIDE * (MAX_ROWS + 1))
        self.style = machine.alloc(0x10)
        self.node = machine.alloc(0x40)
        self.by_sid = {}
        self.rows = ()
        self.node_value = 0
        self.row_index = 0
        self.split_index = 0

    def install(self):
        m = self.machine
        m.hook(ALLOC, self.alloc, 2)
        m.hook(SET_FONT, self.font, 0)
        m.hook(STR_RESOLVE, self.resolve, 0)
        m.hook(SPLIT, self.split, 1)
        m.hook(ASSERT_LINE, self.noop, 0)
        m.hook(FATAL_REPORT, self.noop, 0)
        m.hook(CRT_EXIT, self.exit, 1)

    def noop(self, e):
        return 0

    def exit(self, e):
        raise FatalAssertPath()

    def alloc(self, e):
        size = _reg(e, "ECX")
        name = _reg(e, "EDX")
        line, extra = _u32(e.arg(0)), _u32(e.arg(1))
        self.trace.append(("alloc", size, name, line, extra))
        if size == CONTROL_SIZE:
            return self.ctl
        block = self.row_buf[self.row_index]
        self.row_index += 1
        return block

    def font(self, e):
        self.trace.append(("font", _reg(e, "ECX")))
        return 0

    def resolve(self, e):
        sid = _reg(e, "ECX") & 0xFFFF
        self.trace.append(("resolve", sid))
        return self.by_sid[sid]

    def split(self, e):
        out_a = _reg(e, "EDX")
        out_b = _u32(e.arg(0))
        split = self.rows[self.split_index]["split"]
        self.split_index += 1
        e.mu.mem_write(out_a, struct.pack("<I", _u32(split[0])))
        e.mu.mem_write(out_b, struct.pack("<I", _u32(split[1])))
        self.trace.append(("split", _u32(split[0]), _u32(split[1])))
        return 0

    def prepare(self, cfg):
        m = self.machine
        self.rows = cfg["rows"]
        self.node_value = self.node if cfg["list_node"] == "node" else cfg["list_node"]
        self.row_index = 0
        self.split_index = 0
        m.mu.mem_write(self.ctl, bytes([0xAA]) * 0x100)
        for block in self.row_buf:
            m.mu.mem_write(block, b"\0" * (ROW_SIZE + 0x20))
        for buf in self.text_buf:
            m.mu.mem_write(buf, b"\0" * 0x300)
        m.mu.mem_write(self.entries, b"\0" * (ENTRY_STRIDE * (MAX_ROWS + 1)))
        m.mu.mem_write(self.style, struct.pack("<I", _u32(cfg["font"])))
        m.w32(FLAG_A, cfg["flags_a"])
        m.w32(FLAG_B, cfg["flags_b"])
        m.w32(LIST_HEAD, self.node_value)
        if self.node_value:
            m.w32(self.node_value + LIST_NEXT, 0)
        for i, entry in enumerate(cfg["rows"]):
            base = self.entries + ENTRY_STRIDE * i
            m.w32(base, entry["sid"])
            m.w32(base + 4, entry["key"])
            m.w32(base + 8, entry["value"])
            m.w32(base + 0xC, entry["ident"])
            for j, unit in enumerate(entry["text"]):
                m.mu.mem_write(self.text_buf[i] + 2 * j, struct.pack("<H", unit))
            self.by_sid[entry["sid"]] = self.text_buf[i]

    def label(self, value):
        if value == self.ctl:
            return "ctl"
        if self.node_value and value == self.node_value:
            return "node"
        for i in range(len(self.rows)):
            if value == self.row_buf[i]:
                return f"row{i}"
        return value

    def answer(self):
        m = self.machine
        ctl = {off: m.r32(self.ctl + off) for off in range(0, CONTROL_SIZE, 4)}
        for off in (CTL_HEAD, CTL_SELECTED):
            ctl[off] = self.label(ctl[off])
        rows = []
        for i, entry in enumerate(self.rows):
            block = self.row_buf[i]
            units = [m.r16(block + 2 * j) for j in range(len(entry["text"]) + 1)]
            fields = {off: m.r32(block + off)
                      for off in range(ROW_FIELDS, ROW_LINK + 4, 4)}
            fields[ROW_LINK] = self.label(fields[ROW_LINK])
            rows.append({"text": units, "fields": fields})
        node_link = m.r32(self.node_value + LIST_NEXT) if self.node_value else 0
        return {"ctl": ctl, "rows": rows,
                "list_head": self.label(m.r32(LIST_HEAD)),
                "node_link": self.label(node_link),
                "stack": _u32(m.mu.reg_read(UC_X86_REG_ESP))}

    def run(self, cfg):
        """The events and the answer; the fatal tail raises instead."""
        machine = self.machine
        self.trace = []
        self.prepare(cfg)
        returned = machine.call(FUNC, cfg["width"], cfg["height"], self.entries,
                                self.style, ecx=cfg["parent"], edx=cfg["box"],
                                limit=CALL_LIMIT)
        if _u32(machine.mu.reg_read(UC_X86_REG_EIP)) != emu.RET_MAGIC:
            raise CaseFailure("did not return")
        got = self.answer()
        got["returned"] = self.label(returned)
        return {"events": tuple(self.trace), "answer": got}


def build(machine, seed, **overrides):
    """A case: the two style globals, the descriptor's four words, the rows."""
    rng = random.Random(seed)
    cfg = {"seed": seed,
           "heights": tuple(_u32(machine.r32(FONT_TABLE + 4 * i)) for i in range(4))}
    cfg.update(overrides)
    cfg.setdefault("flags_a", rng.choice([0, 1, 3, rng.getrandbits(16)]))
    cfg.setdefault("flags_b", rng.choice([0, 2, 0x100, rng.getrandbits(16)]))
    cfg.setdefault("font", rng.randrange(4))
    cfg.setdefault("parent", rng.randrange(0, 0x4000))
    cfg.setdefault("box", rng.randrange(0, 0x4000))
    cfg.setdefault("width", rng.randrange(0, 0x400))
    cfg.setdefault("height", rng.choice([rng.randrange(0, 0x40),
                                         rng.getrandbits(16),
                                         rng.getrandbits(31) | 0x80000000]))
    cfg.setdefault("list_node", rng.choice([0, 0, "node"]))
    cfg.setdefault("rows", tuple(make_rows(rng)))
    return cfg


def make_entry(rng, index):
    length = rng.randrange(0, 9)
    return row(0x100 + index,
               key=rng.randrange(0, 0x100),
               key_pad=rng.randrange(0, 256),
               value=rng.choice([0, rng.randrange(0, 0x4000), rng.getrandbits(31)]),
               ident=rng.choice([0, rng.randrange(0, 0x4000), rng.getrandbits(31)]),
               text=tuple(rng.randrange(0x20, 0x7F) for _ in range(length)),
               split=(rng.randrange(0, 0x80), rng.randrange(0, 0x80)))


def make_rows(rng):
    return [make_entry(rng, i) for i in range(rng.randrange(0, MAX_ROWS + 1))]


def model(cfg, claim=None):
    """FUN_005075e0's logic, store by store against the disassembly."""
    heights = cfg["heights"]
    entries = cfg["rows"]
    font = cfg["font"]
    events = []
    if claim != "control_alloc_dropped":
        events.append(("alloc", CONTROL_SIZE, SOURCE_NAME, LINE_CONTROL, 0))
    if claim != "font_first_dropped":
        events.append(("font", font))

    fatal = False
    widths = []
    texts = []
    for entry in entries:
        size = ROW_SIZE + 4 if claim == "row_alloc_size_wrong" else ROW_SIZE
        line = LINE_ROW + 1 if claim == "row_alloc_line_wrong" else LINE_ROW
        if claim != "row_alloc_dropped":
            events.append(("alloc", size, SOURCE_NAME, line, 0))
        if claim != "resolve_dropped":
            events.append(("resolve", entry["sid"]))
        if len(entry["text"]) >= MAX_TEXT:
            fatal = True
            break
        a, _b = entry["split"]
        if claim != "split_dropped":
            events.append(("split", _u32(a), _u32(entry["split"][1])))
        width = a + 8
        if claim == "span_off_by_eight":
            width = a
        elif claim == "span_off_by_one":
            width = a + 9
        elif claim == "split_width_dropped":
            width = 8
        widths.append(width)
        text = list(entry["text"]) + [0]
        if claim == "text_not_copied":
            text = []
        elif claim == "text_terminator_dropped":
            text = list(entry["text"])
        texts.append(text)

    if not fatal and claim != "font_last_dropped":
        events.append(("font", 0 if claim == "font_restore_wrong" else 1))

    chain = [f"row{i}" for i in range(len(entries))]
    if claim == "chain_prepended":
        chain = chain[::-1]
    links = {chain[k]: chain[k + 1] for k in range(len(chain) - 1)}
    if claim == "row_tail_not_linked" and len(chain) >= 2:
        links.pop(chain[-2], None)

    span = max(widths) if widths else 0
    if claim == "span_not_updated":
        span = 0
    elif claim == "span_last_wins" and widths:
        span = widths[-1]

    count = len(entries)
    if claim == "count_not_bumped":
        count = 0
    elif claim == "count_off_by_one":
        count = max(0, len(entries) - 1)

    head = chain[0] if chain else 0
    selected = head
    if claim == "selected_not_set":
        selected = 0
    elif claim == "selected_from_tail":
        selected = chain[-1] if chain else 0

    line = heights[font]
    quarter = line >> 2
    if claim == "quarter_shift_dropped":
        quarter = line
    elif claim == "quarter_shift_wrong":
        quarter = line >> 1
    divisor = line + 2 * quarter
    if claim == "divisor_double_dropped":
        divisor = line
    elif claim == "divisor_quarter_dropped":
        divisor = line + quarter

    flags = _u32(cfg["flags_a"] | cfg["flags_b"])
    if claim == "flag_first_dropped":
        flags = _u32(cfg["flags_b"])
    elif claim == "flag_second_dropped":
        flags = _u32(cfg["flags_a"])
    elif claim == "flag_and_wrong":
        flags = _u32(cfg["flags_a"] & cfg["flags_b"])

    dividend = _signed(cfg["height"])
    if claim == "dividend_style_wrong":
        dividend = _signed(flags)
    elif claim == "dividend_box_wrong":
        dividend = _signed(cfg["box"])
    elif claim == "dividend_width_wrong":
        dividend = _signed(cfg["width"])
    step = _div(dividend, divisor)
    if claim == "floor_division":
        step = dividend // divisor
    if claim != "minus_one_dropped":
        step -= 1

    node = cfg["list_node"]
    if claim == "list_add_dropped":
        list_head, node_link = ("node" if node else 0), 0
    elif node:
        list_head, node_link = "node", "ctl"
    else:
        list_head, node_link = "ctl", 0

    parent, box = cfg["parent"], cfg["box"]
    if claim == "parent_slot_dropped":
        parent = 0
    if claim == "box_slot_dropped":
        box = 0
    width_word, height_word = cfg["width"], cfg["height"]
    if claim == "width_slot_dropped":
        width_word = 0
    if claim == "height_slot_dropped":
        height_word = 0

    ctl = {
        CTL_KIND: 6 if claim == "kind_number_wrong" else KIND,
        CTL_STYLE: flags,
        CTL_PARENT: _u32(parent),
        CTL_BOX: _u32(box),
        CTL_WIDTH: _u32(width_word),
        CTL_HEIGHT: _u32(height_word),
        CTL_DRAW: SLOT_CLICK if claim == "draw_slot_wrong" else DRAW,
        CTL_CLICK: 0 if claim == "click_slot_dropped" else SLOT_CLICK,
        CTL_KEY: 0 if claim == "key_slot_dropped" else SLOT_KEY,
        CTL_MESSAGE: 0 if claim == "message_slot_dropped" else SLOT_MESSAGE,
        CTL_FONT: 0 if claim == "font_slot_dropped" else _u32(font),
        CTL_LINE: _u32(heights[(font + 1) % 4] if claim == "line_height_off_one"
                       else line),
        CTL_QUARTER: _u32(line if claim == "quarter_store_raw" else line >> 2),
        CTL_COUNT: _u32(count),
        CTL_SENTINEL: 0 if claim == "sentinel_dropped" else 0xFFFFFFFF,
        CTL_STEP: _u32(step),
        CTL_SPAN: _u32(span),
        CTL_HEAD: head,
        CTL_SELECTED: selected,
    }
    for off in CLEAR:
        ctl[off] = FILL if claim == "memset_skipped" else 0
    for off in ZEROED:
        ctl[off] = 0

    out_rows = []
    for i in range(len(texts)):
        entry = entries[i]
        ident, value, key = entry["ident"], entry["value"], entry["key"]
        if claim == "row_ident_dropped":
            ident = 0
        elif claim == "row_ident_value_swapped":
            ident, value = value, ident
        elif claim == "row_value_dropped":
            value = 0
        if claim == "row_key_widened":
            key_field = _u32(key)
        elif claim == "row_key_dropped":
            key_field = 0
        else:
            key_field = key & 0xFF
        out_rows.append({"text": texts[i], "fields": {
            ROW_FIELDS: _u32(widths[i]),
            0x204: _u32(ident),
            0x208: 0, 0x20C: 0, 0x210: 0, 0x214: 0,
            0x218: _u32(key_field),
            0x21C: _u32(value),
            ROW_LINK: links.get(f"row{i}", 0),
        }})

    answer = {"ctl": ctl, "rows": out_rows, "list_head": list_head,
              "node_link": node_link, "fatal": fatal,
              "returned": 0 if claim == "return_value_dropped" else "ctl"}
    return events, answer


def verify(rig, cfg, machine, claim=None):
    events, want = model(cfg, claim)
    try:
        got = rig.run(cfg)
    except FatalAssertPath:
        if not want["fatal"]:
            raise CaseFailure("the abort arm ran where the model answers") from None
        if tuple(rig.trace) != tuple(events):
            raise CaseFailure(f"fatal trace got {list(rig.trace)} "
                              f"want {list(events)}") from None
        return
    if want["fatal"]:
        raise CaseFailure("the model expects the abort arm and the run returned")
    if got["events"] != tuple(events):
        at = next((i for i, (a, b) in enumerate(zip(got["events"], events, strict=False)) if a != b),
                  min(len(got["events"]), len(events)))
        raise CaseFailure(f"event {at} got "
                          f"{list(got['events'])[at] if at < len(got['events']) else None} "
                          f"want {list(events)[at] if at < len(events) else None}")
    for name in ("ctl", "rows", "list_head", "node_link", "returned"):
        if got["answer"][name] != want[name]:
            raise CaseFailure(f"{name} got {got['answer'][name]} want {want[name]}")
    if got["answer"]["stack"] != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"stack ended at 0x{got['answer']['stack']:08x}")


FIXED = (
    ("no_rows", dict(rows=())),
    ("one_row", dict(rows=(row(0x100),))),
    ("three_rows", dict(rows=(row(0x100, key=0x20, value=0x0000, ident=0x0200,
                                    text=(0x41,), split=(0x10, 0)),
                              row(0x101, key=0x21, value=0x0100, ident=0x0400,
                                  text=(0x42, 0x43), split=(0x18, 1), key_pad=0x5A),
                              row(0x102, key=0x22, value=0x0200, ident=0x0600,
                                  text=(0x44,), split=(0x20, 2)))),
     ),
    ("widest_first", dict(rows=(row(0x100, split=(0x70, 0)),
                                row(0x101, split=(0x04, 0)),
                                row(0x102, split=(0x33, 0)))),
     ),
    ("font_zero", dict(font=0, height=0x64)),
    ("font_one", dict(font=1, height=0x64)),
    ("font_two", dict(font=2, height=0x64)),
    ("font_three", dict(font=3, height=0x64)),
    ("negative_height", dict(font=0, height=0xFFFFFF9C)),
    ("height_extreme", dict(font=1, height=0x80000000)),
    ("style_words", dict(flags_a=0x0000FFFF, flags_b=0xFFFF0000)),
    ("style_clear", dict(flags_a=0, flags_b=0)),
    ("planted_list", dict(list_node="node")),
    ("long_string", dict(rows=(row(0x100, text=tuple(range(1, MAX_TEXT + 1))),))),
    ("long_string_second", dict(rows=(row(0x100, text=(0x41,), split=(0x20, 0)),
                                      row(0x101, text=tuple(range(1, MAX_TEXT + 1))))),
     ),
    ("wide_text", dict(rows=(row(0x100, key=0xFF, key_pad=0xA5, value=0xFFFFFFFF,
                                 ident=0x80000000,
                                 text=tuple(0x20 + i for i in range(9)),
                                 split=(0x7F, 0x7F)),))),
)


CLAIMS = (
    "control_alloc_dropped", "row_alloc_dropped", "row_alloc_size_wrong",
    "row_alloc_line_wrong", "font_first_dropped", "font_last_dropped",
    "font_restore_wrong", "resolve_dropped", "split_dropped",
    "span_off_by_eight", "span_off_by_one", "split_width_dropped",
    "span_not_updated", "span_last_wins", "count_not_bumped", "count_off_by_one",
    "selected_not_set", "selected_from_tail", "chain_prepended",
    "row_tail_not_linked", "text_not_copied", "text_terminator_dropped",
    "row_ident_dropped", "row_value_dropped", "row_ident_value_swapped",
    "row_key_widened", "row_key_dropped", "kind_number_wrong",
    "flag_first_dropped", "flag_second_dropped", "flag_and_wrong",
    "memset_skipped", "parent_slot_dropped", "box_slot_dropped",
    "width_slot_dropped", "height_slot_dropped", "draw_slot_wrong",
    "click_slot_dropped", "key_slot_dropped", "message_slot_dropped",
    "font_slot_dropped", "line_height_off_one", "quarter_store_raw",
    "quarter_shift_dropped", "quarter_shift_wrong", "divisor_double_dropped",
    "divisor_quarter_dropped", "dividend_style_wrong", "dividend_box_wrong",
    "dividend_width_wrong", "floor_division", "minus_one_dropped",
    "sentinel_dropped", "list_add_dropped", "return_value_dropped",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, **overrides)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            for index, (_name, overrides) in enumerate(FIXED):
                cfg = build(machine, args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()