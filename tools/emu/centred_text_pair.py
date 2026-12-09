# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045fc60, FUN_0045fd80, FUN_0045ffc0 and FUN_004600f0 on game.exe 1.14d,
against models written from their disassembly.

Run: cd tools/emu && .venv/bin/python centred_text_pair.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045fc60 FUN_0045fd80 FUN_0045ffc0 FUN_004600f0

Four front-end text helpers of one family: they take no argument, save `ESI`
(the font id that `set_font` `FUN_00502ef0` answered for `set_font(1)`), ask the
TBL string getter `0x524a30` for a string, hand it to `centered_glyph_draw`
`FUN_004a7080` with a stack word, that string and 0, and end on the tail `JMP`
to `set_font` with the saved id, so the font goes back. `SPECS` holds one row per
function, so a further helper of the family joins with one more row.

`FUN_0045fc60` (0x45fc60..0x45fd13, 180 bytes, 53 instructions), disassembled
2026-12-05:

    PUSH ESI; PUSH EDI; MOV ECX,1; CALL 0x502ef0        set_font(1) -> the old font
    PUSH 0; MOV ECX,0x1430; MOV ESI,EAX; CALL 0x524a30  the TBL string 0x1430
    PUSH EAX; MOV EAX,[0x7a2858]; ADD EAX,0x1c4; PUSH EAX
    MOV EAX,[0x71146c]; CDQ; SUB EAX,EDX; MOV EDI,0xbe; SUB EDI,[0x7a285c]
    MOV ECX,EAX; SAR ECX,1; SUB ECX,0x84; MOV EDX,EDI; CALL 0x4a7080
    CALL 0x408f20; TEST EAX,EAX; PUSH 0; JZ other
        MOV ECX,0x5578; CALL 0x524a30
        MOV ECX,[0x7a2858]; PUSH EAX; ADD ECX,0x1c4; PUSH ECX; JMP drawn
    other:
        MOV ECX,0x1431; CALL 0x524a30
        MOV EDX,[0x7a2858]; PUSH EAX; ADD EDX,0x1c4; PUSH EDX
    drawn:
    MOV EAX,[0x71146c]; CDQ; SUB EAX,EDX; MOV EDI,0xcd; SUB EDI,[0x7a285c]
    MOV ECX,EAX; SAR ECX,1; MOV EDX,EDI; SUB ECX,0x84; CALL 0x4a7080
    POP EDI; MOV ECX,ESI; POP ESI; JMP 0x502ef0          set_font(the old font)

`FUN_0045fd80` (0x45fd80..0x45fdc4, 68 bytes, 18 instructions), disassembled
2026-12-05:

    PUSH ESI; MOV ECX,1; CALL 0x502ef0                  set_font(1) -> the old font
    PUSH 0; MOV ECX,0x13ee; MOV ESI,EAX; CALL 0x524a30  the TBL string 0x13ee
    PUSH EAX; MOV EAX,[0x7a2858]; LEA ECX,[EAX+0x170]   the stack word
    MOV EDX,0x136; SUB EDX,[0x7a285c]; PUSH ECX
    LEA ECX,[EAX+0x110]; CALL 0x4a7080
    MOV ECX,ESI; POP ESI; JMP 0x502ef0                  set_font(the old font)

`FUN_0045fd80` is the one-draw shape of the family: `EDX` (the colour
`centered_glyph_draw` receives) is `0x136 - DAT_007a285c` and `ECX` (the left x)
is `DAT_007a2858 + 0x110` with no halving, so `DAT_0071146c` is not read and
`0x408f20` is not called; the stack word is `DAT_007a2858 + 0x170`.

`FUN_0045ffc0` (0x45ffc0..0x46005f, 159 bytes, 46 instructions), disassembled
2026-12-05:

    PUSH ESI; PUSH EDI; MOV ECX,1; CALL 0x502ef0        set_font(1) -> the old font
    PUSH 0; MOV ECX,0x1430; MOV ESI,EAX; CALL 0x524a30  the TBL string 0x1430
    PUSH EAX; MOV EAX,[0x7a2858]; ADD EAX,0x1c4; PUSH EAX
    MOV EAX,[0x71146c]; CDQ; SUB EAX,EDX; MOV EDI,0xbe; SUB EDI,[0x7a285c]
    MOV ECX,EAX; SAR ECX,1; SUB ECX,0x84; MOV EDX,EDI; CALL 0x4a7080
    CMP dword ptr [0x7a5238],0; MOV ECX,0x1432; JZ other
    MOV ECX,0x5578
    other:
    PUSH 0; CALL 0x524a30; MOV ECX,[0x7a2858]; PUSH EAX; ADD ECX,0x1c4; PUSH ECX
    MOV EAX,[0x71146c]; CDQ; SUB EAX,EDX; MOV EDI,0xcd; SUB EDI,[0x7a285c]
    MOV ECX,EAX; SAR ECX,1; SUB ECX,0x84; MOV EDX,EDI; CALL 0x4a7080
    POP EDI; MOV ECX,ESI; POP ESI; JMP 0x502ef0          set_font(the old font)

`FUN_0045ffc0` is `FUN_0045fc60` with the pick read from a global instead of from
a call: `CMP dword ptr [0x7a5238],0` stands in for `CALL 0x408f20; TEST EAX,EAX`,
so `0x408f20` is not called, and the zero arm's string id is `0x1432` where
`FUN_0045fc60` uses `0x1431`. The `JZ` at 0x460016 and the fall-through both
reach the `PUSH 0` at 0x46001d, so the second string has one call site.

`FUN_004600f0` (0x4600f0..0x460162, 115 bytes, 29 instructions), disassembled
2026-12-05:

    PUSH ESI; MOV ECX,1; CALL 0x502ef0                  set_font(1) -> the old font
    PUSH 0; MOV ECX,0x13ee; MOV ESI,EAX; CALL 0x524a30  the TBL string 0x13ee
    PUSH EAX; MOV EAX,[0x7a2858]; LEA ECX,[EAX+0x12e]; MOV EDX,0x136; SUB EDX,[0x7a285c]
    PUSH ECX; LEA ECX,[EAX+0xce]; CALL 0x4a7080
    PUSH 0; MOV ECX,0x13ef; CALL 0x524a30               the TBL string 0x13ef
    PUSH EAX; MOV EAX,[0x7a2858]; LEA EDX,[EAX+0x1b2]; PUSH EDX
    MOV EDX,0x136; SUB EDX,[0x7a285c]; LEA ECX,[EAX+0x152]; CALL 0x4a7080
    MOV ECX,ESI; POP ESI; JMP 0x502ef0                  set_font(the old font)

`FUN_004600f0` is the two-draw shape with no halved width and no pick: the left x
is `DAT_007a2858 + 0xce` then `+ 0x152`, the stack word is `DAT_007a2858 + 0x12e`
then `+ 0x1b2`, the colour is `0x136 - DAT_007a285c` on both draws, and the two
strings are the consecutive ids `0x13ee` and `0x13ef`. `DAT_0071146c` is not read
and `0x408f20` is not called. Each draw pushes its own `PUSH 0`, at the slot
`entry ESP - 8` both times, and the second draw's three words land on the first
draw's slots.

Both glyph draws go to `centered_glyph_draw` `FUN_004a7080`, which ends on
`RET 0xc` and so pops its three words: the stack word, the TBL string and 0
(client-frontier.md). In `FUN_0045fc60` the stack word is `DAT_007a2858 + 0x1c4`
and the left x is `(w >> 1) - 0x84` with `w` the width of `DAT_0071146c` taken
through `CDQ; SUB EAX,EDX`, that is `w + 1` when `w` is negative as a signed word
and `w` otherwise, shifted right by one as a signed word, and the two colours are
`0xbe` then `0xcd` less `DAT_007a285c`. In `FUN_0045fd80` the stack word is
`DAT_007a2858 + 0x170`, the left x is `DAT_007a2858 + 0x110` and the colour is
`0x136` less `DAT_007a285c`. The second string of `FUN_0045fc60` is `0x5578` when
`0x408f20` answers non-zero and `0x1431` when it answers 0; the second string of
`FUN_0045ffc0` is `0x5578` when `DAT_007a5238` is non-zero and `0x1432` when it
is 0.

Watched memory is the 0x80 bytes from `entry ESP - 0x40` to `entry ESP + 0x40`,
planted as a sentinel pattern before the call. In `FUN_0045fc60` and in
`FUN_0045ffc0`, whose stack the two build to the same depth, the last glyph
draw's return address sits at `entry ESP - 0x18` with its `DAT_007a2858 + 0x1c4`
word, the second string and the 0 of the `PUSH 0` (0x45fcb1 for `FUN_0045fc60`,
0x46001d for `FUN_0045ffc0`) below the entry ESP, then the saved `EDI` and `ESI`
at -0x8 and -0x4 and the return address at the entry ESP. In `FUN_0045fd80` the same window holds the glyph draw's return
address at -0x14 with its `DAT_007a2858 + 0x170` word, the string and the 0 of
the `PUSH 0` at 0x45fd8b, then the saved `ESI` at -0x4 and the return address at
the entry ESP; a sentinel elsewhere proves nothing is written above the entry ESP
or below -0x18. In `FUN_004600f0` the same slots hold the second glyph draw's
return address at -0x14 with its `DAT_007a2858 + 0x1b2` word, the second string
and the 0 of the `PUSH 0` at 0x46012c, then the saved `ESI` at -0x4 and the
return address at the entry ESP. The registers kept are `ESI` (pushed and popped), `EDI` (pushed
and popped by `FUN_0045fc60` and `FUN_0045ffc0`, not touched by `FUN_0045fd80`),
`EBP` (not touched by the three) and `EAX`, the answer of the tail `set_font`. The tail `JMP` leaves
the ESP the entry ESP + 4. The globals are read, not written, and are checked
after the call and before they are restored. `--mutation-check` plants one defect
at a time in the model. `d2d` has no counterpart of these functions.
"""
import argparse
import hashlib
import os
import random
import struct
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EDX)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FONT = 0x502EF0               # set_font: ECX the id, a plain RET, answers the old one
STRING = 0x524A30             # the TBL string: ECX the id, a plain RET
GLYPH = 0x4A7080              # centered_glyph_draw: RET 0xc, three words popped
EXPANSION = 0x408F20          # the expansion check, a plain RET
WIDTH = 0x71146C              # DAT_0071146c, halved for the left x
BASE = 0x7A2858               # DAT_007a2858, added to the stack words
TOP = 0x7A285C                # DAT_007a285c, subtracted from the colours
COLOURS = (0xBE, 0xCD)
STRING_IDS = (0x1430, 0x5578, 0x1431)
PICK_FLAG = 0x7A5238           # DAT_007a5238, the pick FUN_0045ffc0 reads
F_STRING1 = 0x1430
F_PICK_ID = 0x5578
F_ZERO_ID = 0x1432
F_SITE_FONT = 0x45FFCC
F_SITE_STRING1 = 0x45FFDA
F_SITE_GLYPH1 = 0x46000A
F_SITE_STRING2 = 0x460024
F_SITE_GLYPH2 = 0x460056
PTR_OFFSET = 0x1C4
SIBLING_PTR_OFFSET = 0x1C0    # a decoy offset
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4        # emu.call pushes RET_MAGIC, there is no stack argument
ESP_AFTER_RET = ENTRY_ESP + 4  # the tail JMP lands on the return address
FRAME_LOW = ENTRY_ESP - 0x40
FRAME_WORDS = 0x80 // 4
I_SITE = (0x40 - 0x18) // 4   # the pair's last glyph draw, from FRAME_LOW
I_PTR = I_SITE + 1
I_TEXT = I_SITE + 2
I_ZERO = I_SITE + 3
I_EDI = I_SITE + 4
I_ESI = I_SITE + 5
I_RET = I_SITE + 6
# the single draw's slots: one shallower, and no saved EDI
S_I_SITE = (0x40 - 0x14) // 4
S_I_WORD = S_I_SITE + 1
S_I_TEXT = S_I_SITE + 2
S_I_ZERO = S_I_SITE + 3
S_I_ESI = S_I_SITE + 4
S_I_RET = S_I_SITE + 5
SAVED_ESI = 0x22222222        # the incoming ESI, the old font is kept in it
SAVED_EDI = 0x55555555        # the incoming EDI, pushed by the pair only
SAVED_EBP = 0x44444444        # the incoming EBP, not touched
IN_EAX = 0x12345678           # the incoming EAX, the last set_font's answer lands here
# the sites the disassembly puts on the stack, the return address of each call
SITE_FONT = 0x45FC6C
SITE_STRING1 = 0x45FC7A
SITE_GLYPH1 = 0x45FCAA
SITE_EXPANSION = 0x45FCAF
SITE_STRING2_LOD = 0x45FCBF
SITE_STRING2_BASE = 0x45FCD9
SITE_GLYPH2 = 0x45FD0B
S_SITE_FONT = 0x45FD8B
S_SITE_STRING = 0x45FD99
S_SITE_GLYPH = 0x45FDBC
S_FONT_ID = 1
S_STRING_ID = 0x13EE
S_COLOUR = 0x136
S_X_OFFSET = 0x110
S_WORD_OFFSET = 0x170
# FUN_004600f0: two draws, no halving and no pick, the same 0x136 colour twice
T_STRING1 = 0x13EE
T_STRING2 = 0x13EF
T_COLOUR = 0x136
T_X_OFFSETS = (0xCE, 0x152)
T_WORD_OFFSETS = (0x12E, 0x1B2)
T_SITE_FONT = 0x4600FB
T_SITE_STRING1 = 0x460109
T_SITE_GLYPH1 = 0x46012C
T_SITE_STRING2 = 0x460138
T_SITE_GLYPH2 = 0x46015B
# the ends of the dword for the globals
ENDS = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
# (width, base, top, the answer of the expansion check)
FIXED = (
    (0, 0x100, 0xFFFFFFC4, 1),
    (0, 0x100, 0xFFFFFFC4, 0),
    (1, 0x100, 0xFFFFFFC4, 0),
    (1, 0x100, 0xFFFFFFC4, 1),
    (0x7FFFFFFF, 0, 0, 1),
    (0x80000000, 0, 0, 0),
    (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 1),
    (0x80000000, 0x7FFFFFFF, 0x80000000, 0),
    (2, 1, 1, 1),
    (0x7FFFFFFF, 0x80000000, 1, 0),
    (0xFFFFFFFE, 0x300, 0x7FFFFFFF, 1),
    (0xFFFFFFFE, 0x300, 0x7FFFFFFF, 0),
)
# (base, top): the colour 0x136 - top crosses 0 at top 0x136, and both globals
# reach the ends of the dword
SINGLE_FIXED = (
    (0, 0),
    (1, 0x100),
    (0x7FFFFFFF, 0x136),
    (0x80000000, 0x137),
    (0xFFFFFFFF, 0x135),
    (0xFFFFFFFE, 0xFFFFFFFF),
    (0x80000000, 1),
    (0xFFFFFFFE, 0x7FFFFFFF),
    (1, 1),
    (0x7FFFFFFF, 0x80000000),
    (0, 0x136),
    (2, 5),
)
# (width, base, top, the word of DAT_007a5238): the pick is non-zero or 0
FLAG_FIXED = (
    (0, 0x100, 0xFFFFFFC4, 1),
    (0, 0x100, 0xFFFFFFC4, 0),
    (1, 0x100, 0xFFFFFFC4, 0),
    (1, 0x100, 0xFFFFFFC4, 1),
    (0x7FFFFFFF, 0, 0, 1),
    (0x80000000, 0, 0, 0),
    (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 1),
    (0x80000000, 0x7FFFFFFF, 0x80000000, 0),
    (2, 1, 1, 1),
    (0x7FFFFFFF, 0x80000000, 1, 0),
    (0xFFFFFFFE, 0x300, 0x7FFFFFFF, 0x80000000),
    (0xFFFFFFFE, 0x300, 0x7FFFFFFF, 0x7FFFFFFF),
)
ALL_KEYS = ("frame", "fonts", "strings", "draws", "expansions", "left", "esp", "eax",
            "esi", "edi", "ebp")
SINGLE_KEYS = ("frame", "fonts", "strings", "draws", "left", "esp", "eax", "esi",
               "edi", "ebp")
Spec = namedtuple("Spec", ("addr", "name", "plant", "plan", "fixed", "fixed_answers",
                          "random", "mutations", "keys"))


class Rig:
    """One emulator with the globals planted and the frame watched. The answers
    are indexed by slot: 0 and 1 the two set_font calls, 2 and 3 the two string
    calls, 4 and 5 the two glyph draws and 6 the expansion check, so FUN_0045fd80
    fills slots 0, 1, 2 and 4 and leaves 3, 5 and 6 as unused filler."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.saved_globals = tuple(self.machine.r32(address)
                                   for address in (WIDTH, BASE, TOP, PICK_FLAG))
        self.fonts = ()
        self.strings = ()
        self.draws = ()
        self.expansions = ()
        self.answers = ()
        self.machine.hook(FONT, self.on_font, 0)
        self.machine.hook(STRING, self.on_string, 0)
        self.machine.hook(GLYPH, self.on_glyph, 3)
        self.machine.hook(EXPANSION, self.on_expansion, 0)

    def on_font(self, e):
        """0x502ef0: records the return address it is entered with (the entry ESP
        on the tail JMP) and ECX, and answers one word per call."""
        self.fonts += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)),
                        e.mu.reg_read(UC_X86_REG_ESP),
                        e.mu.reg_read(UC_X86_REG_ECX)),)
        return self.answers[len(self.fonts) - 1]

    def on_string(self, e):
        """0x524a30: records the return address it is called from and the id in
        ECX, and answers one word per call."""
        self.strings += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)),
                          e.mu.reg_read(UC_X86_REG_ECX)),)
        return self.answers[2 + len(self.strings) - 1]

    def on_glyph(self, e):
        """0x4a7080: records the return address it is called from, ECX, EDX and
        the three words it takes, and answers one word per call."""
        self.draws += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)),
                        e.mu.reg_read(UC_X86_REG_ECX),
                        e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1), e.arg(2)),)
        return self.answers[4 + len(self.draws) - 1]

    def on_expansion(self, e):
        """0x408f20: records the return address it is called from and answers the
        word the case says."""
        self.expansions += (e.r32(e.mu.reg_read(UC_X86_REG_ESP)),)
        return self.answers[6]

    def run(self, spec, case, answers):
        """Plant the globals and the sentinel frame, call the traced function once
        and return what it wrote and left behind."""
        machine = self.machine
        # the case carries the call arguments as well; only its planted prefix is written
        for address, value in zip(spec.plant, case, strict=False):
            machine.w32(address, value)
        machine.mu.mem_write(FRAME_LOW, struct.pack("<%dI" % FRAME_WORDS,
                                                    *([SENTINEL] * FRAME_WORDS)))
        self.fonts = ()
        self.strings = ()
        self.draws = ()
        self.expansions = ()
        self.answers = answers
        machine.call(spec.addr, ecx=0x99999999, edx=0x88888888,
                     regs=dict(ebp=SAVED_EBP, esi=SAVED_ESI, edi=SAVED_EDI, eax=IN_EAX),
                     limit=CALL_LIMIT)
        left = tuple(machine.r32(address) for address in spec.plant)
        for address, value in zip((WIDTH, BASE, TOP, PICK_FLAG), self.saved_globals, strict=True):
            machine.w32(address, value)
        return {
            "frame": machine.read(FRAME_LOW, FRAME_WORDS * 4),
            "fonts": self.fonts,
            "strings": self.strings,
            "draws": self.draws,
            "expansions": self.expansions,
            "left": left,
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
        }


def pair_fixed_answers(case):
    """The pair's slots, with the expansion check answering what the case says."""
    return (0x0F0F0001, 0x0F0F0002, 0xAAAA0001, 0xBBBB0002, 0xCCCC0001,
            0xDDDD0002, case[3])


def filler_fixed_answers(case):
    """Distinct words for slots 0 to 5; slot 6 is unused filler for the two
    functions that do not call 0x408f20."""
    return (0x0F0F0001, 0x0F0F0002, 0xAAAA0001, 0xBBBB0002, 0xCCCC0001,
            0xDDDD0002, 0x0E0E0007)


def fixed_cases(spec):
    """The cases of a spec's table with a distinct answer per call slot."""
    return [(case, spec.fixed_answers(case)) for case in spec.fixed]


def pair_random(rng):
    """The expansion check answers 0 half of the time so both string ids are
    reached; the three globals run over the ends of the dword, so the halved width
    takes the negative and the positive side of the CDQ and the two colours take
    their ends; each call answers a distinct word."""
    width = rng.choice(ENDS) if rng.getrandbits(2) else rng.getrandbits(32)
    base = rng.choice(ENDS) if rng.getrandbits(2) else rng.getrandbits(32)
    top = rng.choice(ENDS) if rng.getrandbits(2) else rng.getrandbits(32)
    expansion = rng.getrandbits(1)
    if rng.getrandbits(4) == 0:
        expansion = rng.getrandbits(32)
    answers = tuple(rng.getrandbits(32) for _ in range(6)) + (expansion,)
    return ((width, base, top, expansion), answers)


def single_random(rng):
    """The two globals run over the ends of the dword, so the left x, the stack
    word and the colour each take their ends."""
    base = rng.choice(ENDS) if rng.getrandbits(2) else rng.getrandbits(32)
    top = rng.choice(ENDS) if rng.getrandbits(2) else rng.getrandbits(32)
    if rng.getrandbits(3) == 0:
        top = rng.choice((0x135, S_COLOUR, 0x137))       # the colour crosses 0
    answers = tuple(rng.getrandbits(32) for _ in range(7))
    return ((base, top), answers)


def flag_random(rng):
    """As pair_random, but the pick is the global DAT_007a5238: it is 0 about a
    quarter of the time and otherwise runs over the ends of the dword."""
    width = rng.choice(ENDS) if rng.getrandbits(2) else rng.getrandbits(32)
    base = rng.choice(ENDS) if rng.getrandbits(2) else rng.getrandbits(32)
    top = rng.choice(ENDS) if rng.getrandbits(2) else rng.getrandbits(32)
    flag = rng.getrandbits(1) if rng.getrandbits(3) else rng.choice(ENDS[1:])
    if rng.getrandbits(4) == 0:
        flag = rng.getrandbits(32)
    answers = tuple(rng.getrandbits(32) for _ in range(6)) + (0x0E0E0007,)
    return ((width, base, top, flag), answers)


def half(word, mutation=None):
    """DAT_0071146c through CDQ / SUB EAX,EDX then SAR ECX,1 less 0x84."""
    fixed = word + 1 if word >= 0x80000000 else word
    if mutation == "x_sign_fix_dropped":
        fixed = word                                    # bug: the CDQ/SUB dropped

    def shift(value):
        """SAR ECX,1: the sign bit is kept."""
        signed = value - 0x100000000 if value >= 0x80000000 else value
        return (signed >> 1) & 0xFFFFFFFF

    shifted = shift(fixed)
    if mutation == "x_shift_logical":
        shifted = (fixed >> 1) & 0x7FFFFFFF             # bug: a logical shift
    elif mutation == "x_no_shift":
        shifted = fixed                                 # bug: the SAR dropped
    x = (shifted - 0x84) & 0xFFFFFFFF
    if mutation == "x_offset_zero":
        x = shifted                                     # bug: the -0x84 dropped
    elif mutation == "x_offset_sibling":
        x = (shifted - 0x80) & 0xFFFFFFFF               # bug: the sibling's 0x80
    return x


def colour(index, top, mutation=None):
    """0xbe then 0xcd less DAT_007a285c."""
    value = (COLOURS[index] - top) & 0xFFFFFFFF
    if mutation == "colour_no_top":
        value = COLOURS[index]                          # bug: the global not read
    elif mutation == "colour_sign_dropped":
        value = (COLOURS[index] + top) & 0xFFFFFFFF     # bug: the SUB read as an ADD
    elif mutation == "colour_constants_swapped":
        value = (COLOURS[1 - index] - top) & 0xFFFFFFFF  # bug: the two colours swapped
    return value


def pair_plan(case, answers, mutation=None):
    """What FUN_0045fc60 should do and leave behind."""
    width, base, top, expansion = case
    x = half(width, mutation)
    first, second = colour(0, top, mutation), colour(1, top, mutation)
    if mutation == "expansion_test_inverted":
        picked = STRING_IDS[2] if expansion != 0 else STRING_IDS[1]   # bug inverted
    elif mutation == "expansion_ignored":
        picked = STRING_IDS[1]                          # bug: the same id on both arms
    elif mutation == "string_id_sibling":
        picked = STRING_IDS[0]                          # bug: the first draw's id
    else:
        picked = STRING_IDS[1] if expansion != 0 else STRING_IDS[2]
    site_string2 = SITE_STRING2_LOD if picked == STRING_IDS[1] else SITE_STRING2_BASE
    ptr = (base + PTR_OFFSET) & 0xFFFFFFFF
    if mutation == "ptr_word_zero":
        ptr = 0                                         # bug: the global not read
    elif mutation == "ptr_offset_sibling":
        ptr = (base + SIBLING_PTR_OFFSET) & 0xFFFFFFFF  # bug: a wrong offset
    text1, text2 = answers[2], answers[3]
    if mutation == "string_answers_swapped":
        text1, text2 = text2, text1                     # bug: the wrong call's word
    fonts = ((SITE_FONT, ENTRY_ESP - 12, 1), (emu.RET_MAGIC, ENTRY_ESP, answers[0]))
    if mutation == "font_id_zero":
        fonts = ((SITE_FONT, ENTRY_ESP - 12, 0), fonts[1])     # bug: set_font(0)
    elif mutation == "font_restore_zero":
        fonts = (fonts[0], (emu.RET_MAGIC, ENTRY_ESP, 0))       # bug: the old id lost
    elif mutation == "font_restore_from_string":
        fonts = (fonts[0], (emu.RET_MAGIC, ENTRY_ESP, text1))   # bug: another word
    elif mutation == "tail_call_dropped":
        fonts = (fonts[0],)                              # bug: no restore at all
    strings = ((SITE_STRING1, STRING_IDS[0]), (site_string2, picked))
    if mutation == "site_second_call_sibling":
        strings = (strings[0], (SITE_STRING1, picked))   # bug: the first call's site
    draws = ((SITE_GLYPH1, x, first, ptr, text1, 0),
             (SITE_GLYPH2, x, second, ptr, text2, 0))
    if mutation == "glyph_site_sibling":
        draws = (draws[0], (SITE_GLYPH1,) + draws[1][1:])  # bug: the first call's site
    elif mutation == "final_word_one":
        draws = (draws[0], draws[1][:5] + (1,))         # bug: the last word not 0
    elif mutation == "call_sites_empty":
        draws = ()                                      # bug: no draw predicted
    words = [SENTINEL] * FRAME_WORDS
    words[I_SITE] = SENTINEL if mutation == "site_dropped" else SITE_GLYPH2
    words[I_PTR] = SENTINEL if mutation == "ptr_word_dropped" else ptr
    words[I_TEXT] = text2
    words[I_ZERO] = SENTINEL if mutation == "push_zero_dropped" else 0
    words[I_EDI] = SENTINEL if mutation == "edi_not_stored" else SAVED_EDI
    words[I_ESI] = SENTINEL if mutation == "esi_not_stored" else SAVED_ESI
    words[I_RET] = emu.RET_MAGIC
    eax = answers[1]
    if mutation == "returned_zero":
        eax = 0                                         # bug: EAX cleared
    elif mutation == "returned_string":
        eax = text1                                     # bug: another call's word
    elif mutation == "returned_incoming":
        eax = IN_EAX                                    # bug: EAX left alone
    return {
        "frame": struct.pack("<%dI" % FRAME_WORDS, *words),
        "fonts": fonts,
        "strings": strings,
        "draws": draws,
        "expansions": (SITE_EXPANSION,),
        "left": (width, base, top),
        "esp": ENTRY_ESP + (8 if mutation == "esp_tail_cleans" else 4),
        "eax": eax,
        "esi": 0 if mutation == "esi_not_restored" else SAVED_ESI,
        "edi": 0 if mutation == "edi_not_restored" else SAVED_EDI,
        "ebp": 0 if mutation == "ebp_clobbered" else SAVED_EBP,
    }


def single_plan(case, answers, mutation=None):
    """What FUN_0045fd80 should do and leave behind."""
    base, top = case
    x = (base + S_X_OFFSET) & 0xFFFFFFFF
    word = (base + S_WORD_OFFSET) & 0xFFFFFFFF
    if mutation == "x_word_swapped":
        x, word = word, x                               # bug: the two words swapped
    if mutation == "x_no_offset":
        x = base                                        # bug: the LEA's offset dropped
    elif mutation == "word_no_offset":
        word = base                                     # bug: the LEA's offset dropped
    elif mutation == "x_offset_sibling":
        x = (base + PTR_OFFSET) & 0xFFFFFFFF            # bug: the sibling's offset
    colour_word = (S_COLOUR - top) & 0xFFFFFFFF
    if mutation == "colour_no_top":
        colour_word = S_COLOUR                          # bug: the global not read
    elif mutation == "colour_sign_dropped":
        colour_word = (S_COLOUR + top) & 0xFFFFFFFF     # bug: the SUB read as an ADD
    elif mutation == "colour_from_base":
        colour_word = (S_COLOUR - base) & 0xFFFFFFFF    # bug: the wrong global
    elif mutation == "colour_sibling":
        colour_word = (COLOURS[0] - top) & 0xFFFFFFFF   # bug: the sibling's colour
    old, text = answers[0], answers[2]
    if mutation == "string_id_sibling":
        string_id = STRING_IDS[0]                       # bug: the sibling's id
    elif mutation == "string_id_pick":
        string_id = STRING_IDS[1]                       # bug: the sibling's pick
    else:
        string_id = S_STRING_ID
    fonts = ((S_SITE_FONT, ENTRY_ESP - 8, S_FONT_ID),
             (emu.RET_MAGIC, ENTRY_ESP, old))
    if mutation == "font_id_zero":
        fonts = ((S_SITE_FONT, ENTRY_ESP - 8, 0), fonts[1])     # bug: set_font(0)
    elif mutation == "font_restore_zero":
        fonts = (fonts[0], (emu.RET_MAGIC, ENTRY_ESP, 0))       # bug: the old id lost
    elif mutation == "font_restore_from_string":
        fonts = (fonts[0], (emu.RET_MAGIC, ENTRY_ESP, text))    # bug: another word
    elif mutation == "font_restore_from_glyph":
        fonts = (fonts[0], (emu.RET_MAGIC, ENTRY_ESP, answers[4]))
    elif mutation == "tail_call_dropped":
        fonts = (fonts[0],)                              # bug: no restore at all
    elif mutation == "font_site_sibling":
        fonts = ((SITE_FONT, ENTRY_ESP - 8, S_FONT_ID), fonts[1])
    draws = ((S_SITE_GLYPH, x, colour_word, word, text, 0),)
    if mutation == "glyph_site_sibling":
        draws = ((SITE_GLYPH1,) + draws[0][1:],)        # bug: the sibling's site
    elif mutation == "final_word_one":
        draws = (draws[0][:5] + (1,),)                  # bug: the last word not 0
    elif mutation == "draw_call_dropped":
        draws = ()                                      # bug: no draw predicted
    strings = ((S_SITE_STRING, string_id),)
    if mutation == "string_site_sibling":
        strings = ((SITE_STRING1, string_id),)          # bug: the sibling's site
    elif mutation == "string_call_dropped":
        strings = ()                                    # bug: no string predicted
    words = [SENTINEL] * FRAME_WORDS
    words[S_I_SITE] = SENTINEL if mutation == "site_dropped" else S_SITE_GLYPH
    words[S_I_WORD] = SENTINEL if mutation == "word_dropped" else word
    words[S_I_TEXT] = SENTINEL if mutation == "text_dropped" else text
    words[S_I_ZERO] = SENTINEL if mutation == "push_zero_dropped" else 0
    words[S_I_ESI] = SENTINEL if mutation == "esi_not_stored" else SAVED_ESI
    words[S_I_RET] = emu.RET_MAGIC
    eax = answers[1]
    if mutation == "returned_zero":
        eax = 0                                         # bug: EAX cleared
    elif mutation == "returned_font":
        eax = old                                       # bug: the old font id
    elif mutation == "returned_string":
        eax = text                                      # bug: another call's word
    elif mutation == "returned_incoming":
        eax = IN_EAX                                    # bug: EAX left alone
    return {
        "frame": struct.pack("<%dI" % FRAME_WORDS, *words),
        "fonts": fonts,
        "strings": strings,
        "draws": draws,
        "left": (base, top),
        "esp": ENTRY_ESP + (8 if mutation == "esp_tail_cleans" else 4),
        "eax": eax,
        "esi": 0 if mutation == "esi_not_restored" else SAVED_ESI,
        "edi": 0 if mutation == "edi_touched" else SAVED_EDI,
        "ebp": 0 if mutation == "ebp_touched" else SAVED_EBP,
    }


def flag_plan(case, answers, mutation=None):
    """What FUN_0045ffc0 should do and leave behind."""
    width, base, top, flag = case
    x = half(width, mutation)
    first, second = colour(0, top, mutation), colour(1, top, mutation)
    picked = F_PICK_ID if flag != 0 else F_ZERO_ID
    if mutation == "flag_test_inverted":
        picked = F_ZERO_ID if flag != 0 else F_PICK_ID   # bug: the CMP read inverted
    elif mutation == "flag_ignored":
        picked = F_ZERO_ID                                # bug: one id on both arms
    elif mutation == "zero_id_sibling":
        picked = STRING_IDS[2] if flag == 0 else picked   # bug: the sibling's zero id
    ptr = (base + PTR_OFFSET) & 0xFFFFFFFF
    if mutation == "ptr_word_zero":
        ptr = 0                                           # bug: the global not read
    elif mutation == "ptr_offset_sibling":
        ptr = (base + SIBLING_PTR_OFFSET) & 0xFFFFFFFF    # bug: a wrong offset
    text1, text2 = answers[2], answers[3]
    if mutation == "string_answers_swapped":
        text1, text2 = text2, text1                       # bug: the wrong call's word
    fonts = ((F_SITE_FONT, ENTRY_ESP - 12, 1), (emu.RET_MAGIC, ENTRY_ESP, answers[0]))
    if mutation == "font_id_zero":
        fonts = ((F_SITE_FONT, ENTRY_ESP - 12, 0), fonts[1])     # bug: set_font(0)
    elif mutation == "font_restore_zero":
        fonts = (fonts[0], (emu.RET_MAGIC, ENTRY_ESP, 0))        # bug: the old id lost
    elif mutation == "font_restore_from_string":
        fonts = (fonts[0], (emu.RET_MAGIC, ENTRY_ESP, text1))    # bug: another word
    elif mutation == "tail_call_dropped":
        fonts = (fonts[0],)                              # bug: no restore at all
    strings = ((F_SITE_STRING1, F_STRING1), (F_SITE_STRING2, picked))
    if mutation == "string_site_sibling":
        strings = (strings[0], (SITE_STRING1, picked))   # bug: the sibling's site
    draws = ((F_SITE_GLYPH1, x, first, ptr, text1, 0),
             (F_SITE_GLYPH2, x, second, ptr, text2, 0))
    if mutation == "glyph_site_sibling":
        draws = (draws[0], (F_SITE_GLYPH1,) + draws[1][1:])   # bug: the sibling's site
    elif mutation == "final_word_one":
        draws = (draws[0], draws[1][:5] + (1,))         # bug: the last word not 0
    elif mutation == "call_sites_empty":
        draws = ()                                      # bug: no draw predicted
    expansions = ()                                     # 0x408f20 is not called here
    if mutation == "expansion_call_predicted":
        expansions = (SITE_EXPANSION,)                  # bug: a call that is not made
    words = [SENTINEL] * FRAME_WORDS
    words[I_SITE] = SENTINEL if mutation == "site_dropped" else F_SITE_GLYPH2
    words[I_PTR] = SENTINEL if mutation == "ptr_word_dropped" else ptr
    words[I_TEXT] = text2
    words[I_ZERO] = SENTINEL if mutation == "push_zero_dropped" else 0
    words[I_EDI] = SENTINEL if mutation == "edi_not_stored" else SAVED_EDI
    words[I_ESI] = SENTINEL if mutation == "esi_not_stored" else SAVED_ESI
    words[I_RET] = emu.RET_MAGIC
    eax = answers[1]
    if mutation == "returned_zero":
        eax = 0                                         # bug: EAX cleared
    elif mutation == "returned_string":
        eax = text1                                     # bug: another call's word
    elif mutation == "returned_incoming":
        eax = IN_EAX                                    # bug: EAX left alone
    return {
        "frame": struct.pack("<%dI" % FRAME_WORDS, *words),
        "fonts": fonts,
        "strings": strings,
        "draws": draws,
        "expansions": expansions,
        "left": (width, base, top, flag),
        "esp": ENTRY_ESP + (8 if mutation == "esp_tail_cleans" else 4),
        "eax": eax,
        "esi": 0 if mutation == "esi_not_restored" else SAVED_ESI,
        "edi": 0 if mutation == "edi_not_restored" else SAVED_EDI,
        "ebp": 0 if mutation == "ebp_clobbered" else SAVED_EBP,
    }


def text_pair_plan(case, answers, mutation=None):
    """What FUN_004600f0 should do and leave behind."""
    base, top = case
    x = ((base + T_X_OFFSETS[0]) & 0xFFFFFFFF, (base + T_X_OFFSETS[1]) & 0xFFFFFFFF)
    words = ((base + T_WORD_OFFSETS[0]) & 0xFFFFFFFF,
             (base + T_WORD_OFFSETS[1]) & 0xFFFFFFFF)
    if mutation == "x_words_swapped":
        x = (x[1], x[0])                                 # bug: the two LEAs swapped
    elif mutation == "x_no_offset":
        x = (base, base)                                 # bug: the LEA offsets dropped
    elif mutation == "x_offset_sibling":
        x = ((base + S_X_OFFSET) & 0xFFFFFFFF,) * 2      # bug: the sibling's offset
    if mutation == "word_words_swapped":
        words = (words[1], words[0])                     # bug: the two LEAs swapped
    elif mutation == "word_no_offset":
        words = (base, base)                             # bug: the LEA offsets dropped
    elif mutation == "word_offset_sibling":
        words = ((base + S_WORD_OFFSET) & 0xFFFFFFFF,) * 2   # bug: the sibling's offset
    colour = (T_COLOUR - top) & 0xFFFFFFFF
    if mutation == "colour_no_top":
        colour = T_COLOUR                                # bug: the global not read
    elif mutation == "colour_sign_dropped":
        colour = (T_COLOUR + top) & 0xFFFFFFFF           # bug: the SUB read as an ADD
    elif mutation == "colour_from_base":
        colour = (T_COLOUR - base) & 0xFFFFFFFF          # bug: the wrong global
    elif mutation == "colour_sibling":
        colour = (COLOURS[0] - top) & 0xFFFFFFFF         # bug: the sibling's colour
    if mutation == "string_id_sibling":
        ids = (STRING_IDS[0], T_STRING2)                 # bug: the sibling's first id
    elif mutation == "string_id_pick":
        ids = (F_PICK_ID, T_STRING2)                     # bug: the sibling's pick id
    elif mutation == "string_id_second_first":
        ids = (T_STRING1, T_STRING1)                     # bug: the second call's id
    else:
        ids = (T_STRING1, T_STRING2)
    text1, text2 = answers[2], answers[3]
    if mutation == "string_answers_swapped":
        text1, text2 = text2, text1                      # bug: the wrong call's word
    draws = ((T_SITE_GLYPH1, x[0], colour, words[0], text1, 0),
             (T_SITE_GLYPH2, x[1], colour, words[1], text2, 0))
    if mutation == "glyph_site_sibling":
        draws = (draws[0], (SITE_GLYPH1,) + draws[1][1:])    # bug: the sibling's site
    elif mutation == "final_word_one":
        draws = (draws[0], draws[1][:5] + (1,))          # bug: the last word not 0
    elif mutation == "colour_second_sibling":
        draws = (draws[0], draws[1][:2] + ((COLOURS[1] - top) & 0xFFFFFFFF,)
                 + draws[1][3:])                         # bug: the sibling's colour
    elif mutation == "draw_call_dropped":
        draws = (draws[0],)                              # bug: no second draw
    expansions = ()                                      # 0x408f20 is not called here
    if mutation == "expansion_call_predicted":
        expansions = (SITE_EXPANSION,)                   # bug: a call that is not made
    old = answers[0]
    fonts = ((T_SITE_FONT, ENTRY_ESP - 8, S_FONT_ID),
             (emu.RET_MAGIC, ENTRY_ESP, old))
    if mutation == "font_id_zero":
        fonts = ((T_SITE_FONT, ENTRY_ESP - 8, 0), fonts[1])   # bug: set_font(0)
    elif mutation == "font_restore_zero":
        fonts = (fonts[0], (emu.RET_MAGIC, ENTRY_ESP, 0))     # bug: the old id lost
    elif mutation == "font_restore_from_string":
        fonts = (fonts[0], (emu.RET_MAGIC, ENTRY_ESP, text1))  # bug: another word
    elif mutation == "tail_call_dropped":
        fonts = (fonts[0],)                              # bug: no restore at all
    elif mutation == "font_site_sibling":
        fonts = ((SITE_FONT, ENTRY_ESP - 8, S_FONT_ID), fonts[1])
    frame_words = [SENTINEL] * FRAME_WORDS
    frame_words[S_I_SITE] = SENTINEL if mutation == "site_dropped" else T_SITE_GLYPH2
    frame_words[S_I_WORD] = SENTINEL if mutation == "word_dropped" else words[1]
    frame_words[S_I_TEXT] = SENTINEL if mutation == "text_dropped" else text2
    frame_words[S_I_ZERO] = SENTINEL if mutation == "push_zero_dropped" else 0
    frame_words[S_I_ESI] = SENTINEL if mutation == "esi_not_stored" else SAVED_ESI
    frame_words[S_I_RET] = emu.RET_MAGIC
    if mutation == "call_sites_empty":
        draws, strings = (), ()                          # bug: no call predicted
    else:
        strings = ((T_SITE_STRING1, ids[0]), (T_SITE_STRING2, ids[1]))
        if mutation == "string_site_sibling":
            strings = (strings[0], (SITE_STRING1, ids[1]))    # bug: the sibling's site
        elif mutation == "string_call_dropped":
            strings = (strings[0],)                      # bug: no second string
    eax = answers[1]
    if mutation == "returned_zero":
        eax = 0                                          # bug: EAX cleared
    elif mutation == "returned_font":
        eax = old                                        # bug: the old font id
    elif mutation == "returned_string":
        eax = text1                                      # bug: another call's word
    elif mutation == "returned_incoming":
        eax = IN_EAX                                     # bug: EAX left alone
    return {
        "frame": struct.pack("<%dI" % FRAME_WORDS, *frame_words),
        "fonts": fonts,
        "strings": strings,
        "draws": draws,
        "expansions": expansions,
        "left": (base, top),
        "esp": ENTRY_ESP + (8 if mutation == "esp_tail_cleans" else 4),
        "eax": eax,
        "esi": 0 if mutation == "esi_not_restored" else SAVED_ESI,
        "edi": 0 if mutation == "edi_touched" else SAVED_EDI,
        "ebp": 0 if mutation == "ebp_touched" else SAVED_EBP,
    }


FLAG_MUTATIONS = (
    "x_sign_fix_dropped", "x_shift_logical", "x_no_shift", "x_offset_zero",
    "x_offset_sibling", "colour_no_top", "colour_sign_dropped",
    "colour_constants_swapped", "flag_test_inverted", "flag_ignored",
    "zero_id_sibling", "string_answers_swapped", "ptr_word_zero",
    "ptr_offset_sibling", "final_word_one", "font_id_zero", "font_restore_zero",
    "font_restore_from_string", "tail_call_dropped", "string_site_sibling",
    "glyph_site_sibling", "site_dropped", "ptr_word_dropped", "push_zero_dropped",
    "edi_not_stored", "esi_not_stored", "returned_zero", "returned_string",
    "returned_incoming", "esi_not_restored", "edi_not_restored", "ebp_clobbered",
    "esp_tail_cleans", "call_sites_empty", "expansion_call_predicted",
)
PAIR_MUTATIONS = (
    "x_sign_fix_dropped", "x_shift_logical", "x_no_shift", "x_offset_zero",
    "x_offset_sibling", "colour_no_top", "colour_sign_dropped",
    "colour_constants_swapped", "expansion_test_inverted", "expansion_ignored",
    "string_id_sibling", "string_answers_swapped", "ptr_word_zero",
    "ptr_offset_sibling", "final_word_one", "font_id_zero", "font_restore_zero",
    "font_restore_from_string", "tail_call_dropped", "site_second_call_sibling",
    "glyph_site_sibling", "site_dropped", "ptr_word_dropped", "push_zero_dropped",
    "edi_not_stored", "esi_not_stored", "returned_zero", "returned_string",
    "returned_incoming", "esi_not_restored", "edi_not_restored", "ebp_clobbered",
    "esp_tail_cleans", "call_sites_empty",
)
TEXT_PAIR_MUTATIONS = (
    "x_words_swapped", "x_no_offset", "x_offset_sibling", "word_words_swapped",
    "word_no_offset", "word_offset_sibling", "colour_no_top", "colour_sign_dropped",
    "colour_from_base", "colour_sibling", "colour_second_sibling",
    "string_id_sibling", "string_id_pick", "string_id_second_first",
    "string_answers_swapped", "string_site_sibling", "string_call_dropped",
    "final_word_one", "font_id_zero", "font_restore_zero", "font_restore_from_string",
    "tail_call_dropped", "font_site_sibling", "glyph_site_sibling",
    "site_dropped", "word_dropped", "text_dropped", "push_zero_dropped",
    "esi_not_stored", "esi_not_restored", "draw_call_dropped", "call_sites_empty",
    "returned_zero", "returned_font", "returned_string", "returned_incoming",
    "edi_touched", "ebp_touched", "esp_tail_cleans", "expansion_call_predicted",
)
SINGLE_MUTATIONS = (
    "x_word_swapped", "x_no_offset", "word_no_offset", "x_offset_sibling",
    "colour_no_top", "colour_sign_dropped", "colour_from_base", "colour_sibling",
    "string_id_sibling", "string_id_pick", "string_site_sibling", "final_word_one",
    "font_id_zero", "font_restore_zero", "font_restore_from_string",
    "font_restore_from_glyph", "tail_call_dropped", "font_site_sibling",
    "glyph_site_sibling", "site_dropped", "word_dropped", "text_dropped",
    "push_zero_dropped", "esi_not_stored", "esi_not_restored", "draw_call_dropped",
    "string_call_dropped",
    "returned_zero", "returned_font", "returned_string", "returned_incoming",
    "edi_touched", "ebp_touched", "esp_tail_cleans",
)
SPECS = (
    Spec(0x45FC60, "centred_text_pair", (WIDTH, BASE, TOP), pair_plan, FIXED,
         pair_fixed_answers, pair_random, PAIR_MUTATIONS, ALL_KEYS),
    Spec(0x45FD80, "centred_text_single", (BASE, TOP), single_plan, SINGLE_FIXED,
         filler_fixed_answers, single_random, SINGLE_MUTATIONS, SINGLE_KEYS),
    Spec(0x45FFC0, "centred_text_flag_pair", (WIDTH, BASE, TOP, PICK_FLAG), flag_plan,
         FLAG_FIXED, filler_fixed_answers, flag_random, FLAG_MUTATIONS, ALL_KEYS),
    Spec(0x4600F0, "centred_text_frame_pair", (BASE, TOP), text_pair_plan, SINGLE_FIXED,
         filler_fixed_answers, single_random, TEXT_PAIR_MUTATIONS, ALL_KEYS),
)


def check(spec, rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(spec)
    while len(cases) < count:
        cases.append(spec.random(rng))
    for number, case in enumerate(cases):
        inputs, answers = case
        got = rig.run(spec, inputs, answers)
        want = spec.plan(inputs, answers, mutation)
        for key in spec.keys:
            if got[key] != want[key]:
                return (f"case {number} FUN_{spec.addr:08x} {spec.name} "
                        f"inputs={case!r} {key}: got={short(got[key])!r} "
                        f"want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{spec.addr:08x} {spec.name} did not return: "
                    f"eip={got['eip']:08x}")
    return None


def short(value):
    """A frame image is too long to print: show the dwords that differ from the
    sentinel."""
    if isinstance(value, bytes):
        words = struct.unpack("<%dI" % (len(value) // 4), value)
        return tuple(f"{i}:{w:08x}" for i, w in enumerate(words) if w != SENTINEL)
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    for spec in SPECS:
        difference = check(spec, rig, args.seed, args.count)
        if difference:
            raise SystemExit(f"FAIL {difference}")
        ran = max(args.count, len(fixed_cases(spec)))
        print(f"ok: {ran} cases for FUN_{spec.addr:08x} {spec.name}")
        if args.mutation_check:
            for mutation in spec.mutations:
                caught = check(spec, rig, args.seed, args.count, mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} not caught "
                                     f"for FUN_{spec.addr:08x}")
                print(f"caught FUN_{spec.addr:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()