# SPDX-License-Identifier: GPL-3.0-or-later
"""Build one hovered tome's tip, verified on local game.exe 1.14d.

Run: uv run python tome_item_tip.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 0048cff0

`FUN_0048cff0` (0x48cff0..0x48d1c2) takes no arguments and reads the hovered
item at DAT_007bcbf4 (char-panel.md: "a hovered item sets 0x7bcbf4"). Its only
caller is the tooltip dispatcher `FUN_0048dd90`, whose book branch calls it
when `d2d_item_unit_type` answers 0x12 for the hovered item (game_all.c, the
"FUN_0048cff0();" under the type check); ui-module-frontier.md lists the same
helper family for `item_tip_transmogrify`. The body gates on the item being a
book (`FUN_0062b400` == 0x12) and on its Items.txt row existing (`FUN_006335f0`
on item +4; either miss reaches the assert-then-fatal exit arm — `FUN_00408a60`
report at line 0xcf1 or 0xcf5, then `FUN_00681e09` with -1). It then calls
`FUN_00486100` on the item into a zeroed 0x800-byte frame accumulator (the
quantity line d2d's item_text.cpp marks), appends the two storage hints when
panel mode DAT_007bcbf0 is 0 — each hint resolved through `FUN_00524a30` and
appended with `FUN_00526700`, 0x89b first then 0x89e, the opposite order of
the `{ 0x89e, 0x89b }` list item_text.cpp keeps — appends the name codes
(`FUN_0048c060`, item-names.md's own-name function) into a 0x80 buffer and on
into the accumulator, copies the accumulator into a second frame buffer either
through `FUN_0048cea0` (store modes 1..9, per ui-module-frontier.md) or through
`wide_copy`, measures it with `FUN_00502520` and draws it with `FUN_00502280`
at the tooltip slot globals 0x721e3c..0x721e48: the roomy arm when
[0x721e40] minus the measured length is positive, else the other pair of slots
plus that length. The entry's `call 0x6831b0` is the stack probe for the
0x1108-byte frame; it runs for real.

Calling shape used here: none — every input is a global or the hovered item,
planted at its real address (0x7bcbf4 / 0x7bcbf0 and the four tooltip slot
words). Every dependency runs through recording stand-ins (the pattern
item_prop_line_format.py uses): they copy nothing, so the frame accumulator
survives zeroed and the recorded pointers are labelled against EBP. `d2d's`
counterpart is item_text.cpp's book branch ("a tome's own text, all of it
white"); its hint order is the candidate deviation above. The function is
unnamed in names.tsv, so this doc names it `tome_item_tip` for what it does.
Mutants are planted in the model (item-tip.md has no page yet; the claims live
here).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EBP
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EDI, UC_X86_REG_EIP
from unicorn.x86_const import UC_X86_REG_ESI, UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x48CFF0

TEXT_FOR_ID = 0x524A30            # a text by id (tbl-strings.md); no MPQ reads here
UNIT_TYPE = 0x62B400              # item_unit_type: one stack word, answers the ItemTypes index
ROW_GETTER = 0x6335F0             # the Items.txt row of a code (ui-module-frontier.md)
QTY_LINES = 0x486100              # the tome's quantity line into an accumulator (item_text.cpp)
VEC_CTOR = 0x403040               # vector_ctor_iterator: dst, mode, cap, fmt on the stack
NAME_CODES = 0x48C060             # the item's name codes, ECX the item, EDX the buffer, cap
WIDE_APPEND = 0x526700            # the append sibling: finds dst's end, appends text
CEA_LINES = 0x48CEA0              # FUN_0048cea0's lines: ESI the destination, the accumulator pushed
WIDE_COPY = 0x5267E0              # wide_copy: ECX dst, EDX src, up to and incl. NUL
TIP_MEASURE = 0x502520            # measures/formats the tip at the tooltip spot (ret 4)
TIP_DRAW = 0x502280               # draws it: ECX the builder, EDX plus three stack words

HOVER_ITEM = 0x7BCBF4             # the hovered item pointer (char-panel.md)
PANEL_MODE = 0x7BCBF0             # panel mode: 0 closed, 1..9 store panels, else other modes
SLOT_A_LO = 0x721E3C              # tooltip slot globals 0x721e3c..0x721e48 (char-panel.md)
SLOT_A_END = 0x721E40
SLOT_B_LO = 0x721E44
SLOT_B_SPAN = 0x721E48
REPORT_TEXT = 0x6CC837            # the report's source-string global both arms push
LINE_NOT_TOME, LINE_NO_ROW = 0xCF1, 0xCF5   # UI\inv.cpp lines through FUN_00408090

ID_F9E, ID_89B, ID_89E = 0xF9E, 0x89B, 0x89E
TYPE_BOOK = 0x12                  # the ItemTypes index the gate demands
NAME_CAP, LINE_CAP = 0x80, 0x400  # the two vector capacities at 0x48d0c9 / 0x48d113
TEXT_BASE = 0x5A00_0000           # fake text pointers, one per distinct id

# Frame slots relative to EBP from the disassembly: the zeroed accumulator
# (STOSD at 0x48d00c), the name-code buffer, the line buffer and the two words
# FUN_00502520 answers into. The entry pushes ESI/EDI over the two answer slots
# and pops them again after the measure call, so nothing else lands there.
SLOT_ACC = -0x908                 # the accumulator FUN_00486100 fills and every append joins
SLOT_T1 = -0x108                  # the name-code buffer (NAME_CAP bytes)
SLOT_T2 = -0x1108                 # the line buffer (LINE_CAP bytes)
SLOT_V2 = -0x8                    # FUN_00502520's second answer word
SLOT_V1 = -0x4                    # its first: the measured length the emit arms branch on


def s32(x):
    return x & 0xFFFFFFFF


def struct_pack(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


SHAPES = ["hints", "cea_mid", "cea_edge_hi", "far_mode", "null_item", "wrong_type", "bad_row"]


class Case:
    """One case's planted values; the process plant and the model read this object."""

    def __init__(self):
        self.item = True           # DAT_007bcbf4 set
        self.unit_type = TYPE_BOOK
        self.code_hi = 0           # item +4, the code FUN_006335f0 gets
        self.code_lo = 1           # item +0, a different word so the offset is provable
        self.row = True            # the Items.txt row lookup answers
        self.flag = 0              # panel mode at DAT_007bcbf0
        self.slot_a = 0x210        # 0x721e3c / 0x721e44, the emit arms' EDX words
        self.slot_b = 0x211
        self.end = 0x212           # 0x721e40: the roomy arm's stack word and diff base
        self.span = 0x213          # 0x721e48: the narrow arm's stack-word base
        self.v1 = 0                # FUN_00502520's length answer
        self.v2 = 0


def make_case(rng, shape=None):
    """One case per shape; trio shapes stop at their assert, the rest run whole.

    `hints` pins panel mode 0 and the roomy emit arm, `cea_mid` a store mode
    with the narrow arm and a nonzero measured length, `cea_edge_hi` the top of
    the store window, `far_mode` a mode outside every window.
    """
    if shape is None:
        shape = rng.choice(SHAPES)
    case = Case()
    case.code_hi = rng.randrange(0x100, 0x300)
    case.code_lo = rng.randrange(0x100, 0x300)
    while case.code_lo == case.code_hi:               # the two words must differ
        case.code_lo = rng.randrange(0x100, 0x300)
    pool = [rng.randrange(0x200, 0xE00) for _ in range(4)]
    rng.shuffle(pool)
    case.slot_a, case.end, case.slot_b, case.span = pool
    case.v2 = rng.randrange(1, 0x80)

    if shape == "null_item":
        case.item = False
    elif shape == "wrong_type":
        case.unit_type = rng.choice([t for t in range(0x10, 0x24) if t != TYPE_BOOK])
    elif shape == "bad_row":
        case.row = False
    elif shape == "hints":
        case.flag = 0                                  # storage hints show; the roomy arm
        case.end = rng.randrange(0x400, 0xD00)
        case.v1 = case.end - rng.randrange(1, 0x80)   # [0x721e40] - v1 > 0
    elif shape == "cea_mid":
        case.flag = 5                                  # a store mode: FUN_0048cea0's lines
        case.end = rng.randrange(0x300, 0xA00)
        case.v1 = case.end + rng.randrange(1, 0x200)  # the narrow arm, v1 != 0
    elif shape == "cea_edge_hi":
        case.flag = 9                                  # the top of the 1..9 window
        if rng.randrange(2):
            case.end = rng.randrange(0x400, 0xD00)
            case.v1 = case.end - rng.randrange(1, 0x80)
        else:
            case.end = rng.randrange(0x300, 0xA00)
            case.v1 = case.end + rng.randrange(1, 0x200)
    elif shape == "far_mode":                          # no window at all: wide_copy copies
        case.flag = rng.choice([rng.randrange(0xA, 0x40), s32(-rng.randrange(1, 8))])
        if rng.randrange(2):
            case.end = rng.randrange(0x400, 0xD00)
            case.v1 = case.end - rng.randrange(1, 0x80)
        else:
            case.end = rng.randrange(0x300, 0xA00)
            case.v1 = case.end + rng.randrange(1, 0x200)
    return case


def text_pointers(case):
    """One distinct fake pointer per resolved id; unknown ids share a sentinel."""
    texts = {}
    n = 0
    for msg_id in (ID_F9E, ID_89B, ID_89E):
        texts[msg_id] = TEXT_BASE + n * 0x40
        n += 1
    return texts


def resolve(texts, msg_id):
    return texts.get(msg_id, 0x5FFF_FFFF)


class Model:
    """FUN_0048cff0's own logic; each branch below cites the disassembly it comes from."""

    def __init__(self, mutation=None):
        self.m = mutation

    def expected(self, case):
        m = self.m
        texts = text_pointers(case)

        def sref(msg_id):
            return f"{resolve(texts, msg_id):#x}"     # the fake text pointer as the rig labels it

        tr = [("id", f"{ID_F9E:#x}")]                 # 0x48d00e..0x48d018: the f9e text into ESI
        if not case.item and m != "null_guard_dropped":      # TEST/JE at 0x48d01f
            return _trio(tr, LINE_NOT_TOME)
        code = case.code_lo if m == "code_field_wrong" else case.code_hi
        kind = case.unit_type
        tr.append(("unit", "item"))                   # 0x48d027..0x48d02d: the book check
        if kind != TYPE_BOOK and m != "unit_gate_dropped":      # CMP/JNE at 0x48d02d
            return _trio(tr, LINE_NOT_TOME)
        tr.append(("row", s32(code)))                 # 0x48d047..0x48d04d: the row of item +4
        if not case.row and m != "row_gate_dropped":          # TEST/JNZ at 0x48d04d
            return _trio(tr, LINE_NO_ROW)

        tr.append(("qty", "item", "acc"))             # 0x48d070..0x48d07d: EBX/EDI register call
        want_hints = case.flag != 0 if m == "hint_gate_inverted" else case.flag == 0
        if want_hints:                                # CMP/JNE at 0x48d082: mode 0 only
            first = [("id", f"{ID_89B:#x}"), ("cat", "acc", sref(ID_89B)), ("cat", "acc", sref(ID_F9E))]
            second = [("id", f"{ID_89E:#x}"), ("cat", "acc", sref(ID_89E)), ("cat", "acc", sref(ID_F9E))]
            if m == "hint_pair_swapped":              # the port's { 0x89e, 0x89b } order
                first, second = second, first
            tr += first + second                      # 0x48d08c..0x48d0bf

        fmt = f"{0x42F530:#x}"                        # the shared format word both ctors push
        tr.append(("ctor", "t1", 2, NAME_CAP, fmt))   # 0x48d0c4..0x48d0d7
        tr.append(("fill", "item", "t1", NAME_CAP))   # 0x48d0dc..0x48d0ed: the name codes
        tr.append(("cat", "acc", "t1"))               # 0x48d103..0x48d109
        cap2 = NAME_CAP if m == "temp2_cap_copied" else LINE_CAP
        tr.append(("ctor", "t2", 2, cap2, fmt))       # 0x48d10e..0x48d121
        window = 1 <= case.flag <= 9 if m != "cea_window_off_by_one" else 1 <= case.flag <= 8
        if window:                                    # unsigned CMP at 0x48d126..0x48d132
            tr.append(("cea", "t2", "acc"))           # 0x48d141: ESI the destination, acc pushed
        elif m == "wcopy_pair_swapped":
            tr.append(("wcopy", "acc", "t2"))         # 0x48d154 would be reversed
        else:
            tr.append(("wcopy", "t2", "acc"))         # 0x48d148..0x48d154

        tr.append(("fmt", "t2", "v2", "v1"))          # 0x48d164..0x48d171: ret 4, two answers
        arm_a = (case.end - case.v1) > 0              # signed TEST/JLE at 0x48d183..0x48d18b;
        # every planted slot word is a small positive, so plain integer arithmetic
        # reproduces the signed test exactly
        if m == "emit_arm_flipped":
            arm_a = not arm_a
        if arm_a:                                     # 0x48d18d..0x48d19a
            edx_val, arg0 = case.slot_a, case.end
            if m == "emit_a_src_swapped":             # the EDX word and the pushed end trade
                edx_val, arg0 = arg0, edx_val
        else:                                         # 0x48d1a3..0x48d1b8
            edx_val = case.slot_b
            arg0 = case.span if m == "emit_b_add_dropped" else s32(case.span + case.v1)
        tr.append(("emit", "t2", s32(edx_val), s32(arg0), 0, 0))
        return tr


def _trio(tr, line):
    """The assert-then-fatal exit both gates share (0x48d051..0x48d06b). The
    report takes the text global first and the assert's answer second: at the
    call 0x6cc837 sits on top of the stack (pushed last, 0x48d05c)."""
    return list(tr) + [("assert", s32(line)), ("report", REPORT_TEXT, s32(line)), ("fatal", s32(-1))]


class Rig:
    """Runs one case on game.exe with every external call hooked and recorded."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        self.item = self.machine.alloc(0x20)
        self.row_row = self.machine.alloc(0x1A8)      # an Items.txt row's worth of bytes
        for hook, handler in ((TEXT_FOR_ID, self.on_text), (UNIT_TYPE, self.on_unit_type),
                              (ROW_GETTER, self.on_row), (QTY_LINES, self.on_qty_lines),
                              (VEC_CTOR, self.on_vec_ctor), (NAME_CODES, self.on_name_codes),
                              (WIDE_APPEND, self.on_append), (CEA_LINES, self.on_cea),
                              (WIDE_COPY, self.on_wide_copy), (TIP_MEASURE, self.on_measure),
                              (TIP_DRAW, self.on_draw), (0x408090, self.on_assert_line),
                              (0x408A60, self.on_report), (0x681E09, self.on_fatal)):
            nstack = {UNIT_TYPE: 1, ROW_GETTER: 1, VEC_CTOR: 4, NAME_CODES: 1, CEA_LINES: 1,
                      TIP_MEASURE: 1, TIP_DRAW: 3}.get(hook, 0)
            self.machine.hook(hook, handler, nstack)
        self.case = None
        self.ebp = None
        self.trace = []
        self.fatal_value = None

    # --- stand-ins: each records what FUN_0048cff0 hands over and answers per case
    def on_text(self, e):
        msg_id = self.mu.reg_read(UC_X86_REG_ECX)
        self.capture(e)
        self.trace.append(("id", f"{msg_id:#x}"))
        return resolve(text_pointers(self.case), msg_id)

    def on_unit_type(self, e):
        item = self.machine.arg(0)
        self.capture(e)
        if item != self.item:
            raise CaseFailure(f"UNIT_TYPE got {item:#x}, not the hovered item")
        self.trace.append(("unit", "item"))
        return s32(self.case.unit_type)

    def on_row(self, e):
        code = self.machine.arg(0)
        self.capture(e)
        if code != self.case.code_hi:
            raise CaseFailure(f"ROW_GETTER got {code:#x}, not the item's +4 word")
        self.trace.append(("row", s32(code)))
        return self.row_row if self.case.row else 0

    def on_qty_lines(self, e):                        # FUN_00486100: EBX the item, EDI the frame
        self.capture(e)
        ebx = self.mu.reg_read(UC_X86_REG_EBX)
        edi = self.mu.reg_read(UC_X86_REG_EDI)
        if (self.label(ebx), self.label(edi)) != ("item", "acc"):
            raise CaseFailure(f"QTY_LINES args {(hex(ebx), hex(edi))} are not (item, acc)")
        self.trace.append(("qty", "item", "acc"))
        return 0

    def on_vec_ctor(self, e):
        dst = self.machine.arg(0)
        mode = s32(self.machine.arg(1))
        cap = s32(self.machine.arg(2))
        fmt = self.machine.arg(3)
        self.capture(e)
        if self.label(dst) not in ("t1", "t2"):
            raise CaseFailure(f"VEC_CTOR dst {dst:#x} is neither frame buffer")
        self.trace.append(("ctor", self.label(dst), mode, cap, f"{fmt:#x}"))
        return 0

    def on_name_codes(self, e):                       # FUN_0048c060: ECX the item, EDX the dst
        self.capture(e)
        ecx = self.mu.reg_read(UC_X86_REG_ECX)
        edx = self.mu.reg_read(UC_X86_REG_EDX)
        cap = s32(self.machine.arg(0))
        if (self.label(ecx), self.label(edx)) != ("item", "t1"):
            raise CaseFailure(f"NAME_CODES args {(hex(ecx), hex(edx))} are not (item, t1)")
        self.trace.append(("fill", "item", "t1", cap))
        return 0

    def on_append(self, e):
        self.capture(e)
        self.trace.append(("cat", self.label(self.mu.reg_read(UC_X86_REG_ECX)),
                           self.label(self.mu.reg_read(UC_X86_REG_EDX))))
        return 0

    def on_cea(self, e):                              # FUN_0048cea0: ESI the dst, acc pushed
        self.capture(e)
        esi = self.mu.reg_read(UC_X86_REG_ESI)
        arg = self.machine.arg(0)
        if (self.label(esi), self.label(arg)) != ("t2", "acc"):
            raise CaseFailure(f"CEA_LINES args {(hex(esi), hex(arg))} are not (t2, acc)")
        self.trace.append(("cea", "t2", "acc"))
        return 0

    def on_wide_copy(self, e):
        self.capture(e)
        self.trace.append(("wcopy", self.label(self.mu.reg_read(UC_X86_REG_ECX)),
                           self.label(self.mu.reg_read(UC_X86_REG_EDX))))
        return 0

    def on_measure(self, e):                          # FUN_00502520: answers v2 at EDX, v1 pushed
        self.capture(e)
        ecx = self.mu.reg_read(UC_X86_REG_ECX)
        edx = self.mu.reg_read(UC_X86_REG_EDX)
        arg = self.machine.arg(0)
        if (self.label(ecx), self.label(edx), self.label(arg)) != ("t2", "v2", "v1"):
            raise CaseFailure(f"MEASURE args {(hex(ecx), hex(edx), hex(arg))} are not (t2, v2, v1)")
        self.mu.mem_write(edx, struct_pack(s32(self.case.v2)))
        self.mu.mem_write(arg, struct_pack(s32(self.case.v1)))
        self.trace.append(("fmt", "t2", "v2", "v1"))
        return s32(self.case.v1)

    def on_draw(self, e):                             # FUN_00502280: three stack words per arm
        self.capture(e)
        ecx = self.mu.reg_read(UC_X86_REG_ECX)
        edx = s32(self.mu.reg_read(UC_X86_REG_EDX))
        if self.label(ecx) != "t2":
            raise CaseFailure(f"DRAW builder {ecx:#x} is not t2")
        self.trace.append(("emit", "t2", edx, s32(self.machine.arg(0)),
                           s32(self.machine.arg(1)), s32(self.machine.arg(2))))
        return 0

    def on_assert_line(self, e):                      # FUN_00408090: record the line number
        self.capture(e)
        line = s32(self.machine.arg(0))
        self.trace.append(("assert", line))
        return line                                  # that answer is what the report takes

    def on_report(self, e):                           # FUN_00408a60: swallow the report call
        self.capture(e)
        self.trace.append(("report", s32(self.machine.arg(0)), s32(self.machine.arg(1))))
        return 0

    def on_fatal(self, e):                            # FUN_00681e09: never returns here
        self.capture(e)
        self.fatal_value = s32(self.machine.arg(0))
        self.trace.append(("fatal", self.fatal_value))
        raise Fatal(self.fatal_value)

    def capture(self, e):
        self.ebp = self.mu.reg_read(UC_X86_REG_EBP)

    # --- plumbing
    def label(self, addr):
        """Frame slots become names; the planted buffers stay recognisable."""
        if self.ebp is not None:
            for name, off in (("acc", SLOT_ACC), ("t1", SLOT_T1), ("t2", SLOT_T2),
                              ("v2", SLOT_V2), ("v1", SLOT_V1)):
                if addr == s32(self.ebp + off):
                    return name
        if addr == self.item:
            return "item"
        return f"{addr:#x}"

    def plant(self):
        """Writes the hovered item, the panel mode and the tooltip slot words."""
        mu = self.mu
        if self.case.item:
            mu.mem_write(self.item, struct_pack(s32(self.case.code_lo)) +
                         struct_pack(s32(self.case.code_hi)))
        else:
            mu.mem_write(self.item, b"\0" * 8)
        mu.mem_write(HOVER_ITEM, struct_pack(self.item if self.case.item else 0))
        mu.mem_write(PANEL_MODE, struct_pack(s32(self.case.flag)))
        for addr, value in ((SLOT_A_LO, self.case.slot_a), (SLOT_A_END, self.case.end),
                            (SLOT_B_LO, self.case.slot_b), (SLOT_B_SPAN, self.case.span)):
            mu.mem_write(addr, struct_pack(s32(value)))

    def run(self, case):
        self.case = case
        self.trace = []
        self.ebp = None
        self.fatal_value = None
        self.plant()
        try:
            eax = self.machine.call(FUNC, limit=4_000_000)
        except Fatal:                                # the fatal arm's events are already traced
            return list(self.trace), None
        mu = self.mu
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure("did not return")
        if mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise CaseFailure(f"stack ended at {mu.reg_read(UC_X86_REG_ESP):#x}")
        # The stand-ins copy nothing: the answers FUN_00502520 planted and the
        # zeroed accumulator must survive untouched (the STOSD ran, no copier wrote).
        if self.mu.mem_read(s32(self.ebp + SLOT_V1), 4) != struct_pack(s32(case.v1)):
            raise CaseFailure("the v1 answer word did not survive")
        if self.mu.mem_read(s32(self.ebp + SLOT_V2), 4) != struct_pack(s32(case.v2)):
            raise CaseFailure("the v2 answer word did not survive")
        if any(self.mu.mem_read(s32(self.ebp + SLOT_ACC) + 4 * i, 4) != b"\0\0\0\0" for i in range(4)):
            raise CaseFailure("the stand-ins copy nothing; the accumulator changed")
        return list(self.trace), eax


class Fatal(Exception):
    def __init__(self, value):
        super().__init__(value)
        self.value = value


class CaseFailure(Exception):
    pass


def check_case(rig, case, mutation=None):
    got, eax = rig.run(case)
    want = Model(mutation).expected(case)
    if got != want:
        raise CaseFailure(f"flag {case.flag} type {case.unit_type:#x}: trace mismatch\n  got  {got}\n  want {want}")
    if want[-1] == ("fatal", s32(-1)):
        if eax is not None:
            raise CaseFailure("the fatal arm returned instead of exiting")
    elif eax != 0:
        # void function: the last stand-in's answer, zero by contract, comes back in EAX
        raise CaseFailure(f"returned {eax:#x}, expected the stand-ins' 0")


SHAPE_FOR_MUTATION = {
    "hint_pair_swapped": "hints",
    "hint_gate_inverted": "cea_mid",
    "temp2_cap_copied": "cea_mid",
    "cea_window_off_by_one": "cea_edge_hi",
    "wcopy_pair_swapped": "far_mode",
    "emit_arm_flipped": "hints",
    "emit_a_src_swapped": "hints",
    "emit_b_add_dropped": "cea_mid",
    "code_field_wrong": "far_mode",
    "unit_gate_dropped": "wrong_type",
    "row_gate_dropped": "bad_row",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261224)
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

    made = 0
    while made < args.count:                          # every shape appears at least once
        if made < len(SHAPES):
            case = make_case(rng, shape=SHAPES[made])
        else:
            case = make_case(rng)
        check_case(rig, case)
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} tome_item_tip")

    if args.mutation_check:
        mutants = [
            ("appends the 0x89e hint before the 0x89b one, the port's order", "hint_pair_swapped"),
            ("takes the hint branch for every open panel mode, not only mode 0", "hint_gate_inverted"),
            ("inits the line buffer with the name buffer's capacity", "temp2_cap_copied"),
            ("closes the store-mode window at 8 instead of 9", "cea_window_off_by_one"),
            ("swaps the copy's destination and source outside the window", "wcopy_pair_swapped"),
            ("takes the other tooltip slot pair when space remains", "emit_arm_flipped"),
            ("trades the slot word and the end pointer on the roomy emit", "emit_a_src_swapped"),
            ("forgets to add the measured length on the narrow emit", "emit_b_add_dropped"),
            ("reads the row code from the item's first word, not its +4", "code_field_wrong"),
            ("accepts every item type, not only books", "unit_gate_dropped"),
            ("carries on when the Items.txt row is missing", "row_gate_dropped"),
        ]
        for name, mutation in mutants:
            case = make_case(rng, shape=SHAPE_FOR_MUTATION[mutation])   # structural forcing
            check_case(rig, case)                # the witness must agree before the mutant runs
            try:
                check_case(rig, case, mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()