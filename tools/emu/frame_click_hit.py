# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004601f0, FUN_004602e0 and FUN_004603e0 on game.exe 1.14d, against models
written from their disassembly.

Run: cd tools/emu && .venv/bin/python frame_click_hit.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004601f0 FUN_004602e0 FUN_004603e0

Three helpers of the client frame's click test. `SPECS` holds one row per function,
with the answer slots and the watched frame of that function, so a further helper
of the family joins with one more row. Both helpers take one stack word `record`
(argument on the stack, cleaned by the function, `ret 4`), read it through
`[ebp+8]`, store 1 at `record + 0x18` and 0 at `record + 0x1c`, and hand the
record to `0x420290` (the record's thunk, one stack word the callee pops) as
their last call, so EAX is that call's answer and the `ret 4` leaves the entry
ESP + 8 on both paths. Both read the same two rectangles: `DAT_007a2858 + 0xce`
and `DAT_007a2858 + 0x152` on the left, `0x60` wide with the upper bound reached,
and `0x136 - DAT_007a285c` less `0x20` to `0x136 - DAT_007a285c` on the top, the
four tests signed (`CMP` with `JL` and `JG`); the cursor x comes from `0x468730`
(a plain `RET`) and the y from `0x468740`.

`FUN_004601f0` (0x4601f0..0x4602d2, 227 bytes, 72 instructions), disassembled
2026-12-05:

    PUSH EBP; MOV EBP,ESP; PUSH EBX; PUSH ESI; PUSH EDI
    MOV EDI,[0x7a2858]; MOV ESI,0x136; SUB ESI,[0x7a285c]; ADD EDI,0xce
    CALL 0x468730; MOV EBX,EAX; CALL 0x468740         the cursor x then y
    CMP EBX,EDI; JL other; ADD EDI,0x60; CMP EBX,EDI; JG other
    LEA ECX,[ESI-0x20]; CMP EAX,ECX; JL other; CMP EAX,ESI; JG other
    MOV ESI,1; MOV dword ptr [0x7a524c],ESI
    shared:
    PUSH 0; PUSH 0; XOR EDX,EDX; PUSH 0; LEA ECX,[EDX+4]; MOV dword ptr [0x7a5248],ESI
    CALL 0x4b9a00                                     ECX 4, EDX 0, three stack words
    MOV EAX,[EBP+8]; PUSH EAX; MOV dword ptr [EAX+0x18],ESI; MOV dword ptr [EAX+0x1c],0
    CALL 0x420290                                     the record, one word the callee pops
    POP EDI; POP ESI; POP EBX; POP EBP; RET 4
    other:
    MOV EDI,[0x7a2858]; MOV ESI,0x136; SUB ESI,[0x7a285c]; ADD EDI,0x152
    CALL 0x468730; MOV EBX,EAX; CALL 0x468740
    CMP EBX,EDI; JL miss; ADD EDI,0x60; CMP EBX,EDI; JG miss
    LEA EDX,[ESI-0x20]; CMP EAX,EDX; JL miss; CMP EAX,ESI; JG miss
    MOV ESI,1; MOV dword ptr [0x7a5250],ESI; JMP shared
    miss:
    CALL 0x44da70                                     the clear clicks
    MOV EAX,[EBP+8]; PUSH EAX; MOV dword ptr [EAX+0x18],1; MOV dword ptr [EAX+0x1c],0
    CALL 0x420290
    POP EDI; POP ESI; POP EBX; POP EBP; RET 4

One stack word `record`, read through `[ebp+8]`; `ECX` and `EDX` carry nothing in.
A hit of the first rectangle stores 1 at `DAT_007a524c`, a hit of the second
(after the first missed) 1 at `DAT_007a5250`, then 1 at `DAT_007a5248` on either
hit, and `0x4b9a00` (the sound start) runs with `ECX` 4, `EDX` 0 and the three
stack words 0 that the callee pops. A miss of both runs `0x44da70` (the clear
clicks, a plain `RET`) instead of that block. `EBP`, `EBX`, `ESI` and `EDI` are
pushed and popped again on both paths, so all four come back as they went in.

`FUN_004602e0` (0x4602e0..0x4603d4, 245 bytes, 67 instructions), disassembled
2026-12-05:

    PUSH EBP; MOV EBP,ESP; PUSH ESI; XOR ESI,ESI
    CMP dword ptr [0x7a5248],ESI; MOV dword ptr [0x7a524c],ESI; MOV dword ptr [0x7a5250],ESI
    JZ 0x4603b8                                       the gate: DAT_007a5248 read as 0
    PUSH EBX; PUSH EDI
    MOV EDI,[0x7a2858]; MOV ESI,0x136; SUB ESI,[0x7a285c]; ADD EDI,0xce
    CALL 0x468730; MOV EBX,EAX; CALL 0x468740
    CMP EBX,EDI; JL tested_b; ADD EDI,0x60; CMP EBX,EDI; JG tested_b
    LEA ECX,[ESI-0x20]; CMP EAX,ECX; JL tested_b; CMP EAX,ESI; JG tested_b
    MOV dword ptr [0x7a5258],1; MOV dword ptr [0x7a5248],0
    tested_b:
    MOV EDI,[0x7a2858]; MOV ESI,0x136; SUB ESI,[0x7a285c]; ADD EDI,0x152
    CALL 0x468730; MOV EBX,EAX; CALL 0x468740
    CMP EBX,EDI; JL shared; ADD EDI,0x60; CMP EBX,EDI; JG shared
    LEA EDX,[ESI-0x20]; CMP EAX,EDX; JL shared; CMP EAX,ESI; JG shared
    MOV dword ptr [0x7a525c],1; MOV dword ptr [0x7a5248],0
    shared:
    MOV EAX,[EBP+8]; PUSH EAX; MOV dword ptr [EAX+0x18],1; MOV dword ptr [EAX+0x1c],0
    CALL 0x420290
    POP EDI; POP EBX; POP ESI; POP EBP; RET 4
    0x4603b8:
    CALL 0x44da70                                     the clear clicks
    MOV EAX,[EBP+8]; PUSH EAX; MOV dword ptr [EAX+0x18],1; MOV dword ptr [EAX+0x1c],ESI
    CALL 0x420290                                     ESI is still 0 there
    POP ESI; POP EBP; RET 4

The word at `DAT_007a5248` is read once, against 0, before the two words
`DAT_007a524c` and `DAT_007a5250` take it, so those two take 0 whatever the gate
holds; on a 0 gate `EBX` and `EDI` are not pushed at all and the clear clicks run
instead of the tests. `ECX` and `EDX` carry nothing in. On a non-zero gate both
rectangles are tested, the second whether or not the first hit, and a hit of the
first stores 1 at `DAT_007a5258`, a hit of the second 1 at `DAT_007a525c`, and
each of those two stores is followed by 0 at `DAT_007a5248`; when neither hits,
`DAT_007a5248` keeps the word it came in with. `EBX` and `EDI` are pushed and
popped again on the gate path but not on the clear path, where nothing writes
them, so all four registers come back as they went in on both paths.

`FUN_004603e0` (0x4603e0..0x460416, 55 bytes, 11 instructions), disassembled
2026-12-05, is the same tail without a test:

    PUSH EBP; MOV EBP,ESP
    MOV dword ptr [0x7a5258],1; MOV dword ptr [0x7a5248],0
    CALL 0x44da70                                     the clear clicks
    MOV EAX,[EBP+8]; PUSH EAX; MOV dword ptr [EAX+0x18],1; MOV dword ptr [EAX+0x1c],0
    CALL 0x420290
    POP EBP; RET 4

One stack word `record`, read through `[ebp+8]`; `ECX` and `EDX` carry nothing in.
The word at `DAT_007a5258` takes the constant 1 and the word at `DAT_007a5248` the
constant 0, then `0x44da70` (the clear clicks, a plain `RET`) runs, then the two
record stores and the thunk, so this is the clear path of `FUN_004602e0` with the
two stores of its gate path taken as they are on a hit of the first rectangle.
Only `EBP` is pushed, so `EBX`, `ESI` and `EDI` come back as they went in, and the
clear clicks' return address at `entry ESP - 0x08` is overwritten by the record
push, so its site is only visible in the call log.

Watched memory is the 0x40 bytes from `entry ESP - 0x30` to `entry ESP + 0x10`
for `FUN_004602e0`, planted as a sentinel pattern, where `entry ESP` is the slot
`machine.call` leaves its return address in; `FUN_004603e0` watches 0x30 bytes
from `entry ESP - 0x20` and writes five slots: the `0x420290` return address at
`entry ESP - 0x0c`, the record word at `-0x08`, `EBP` at `-0x04`, the return
address and the argument word at and above the entry ESP. `FUN_004601f0` watches
0x80 bytes from `entry ESP - 0x40` and pushes five words and its call one more: on
a hit path the sound call's return address at `entry ESP - 0x20`, the three words
it is entered with at `-0x1c..-0x14`, the `0x420290` return address at `-0x18`,
the record word at `-0x14`, the four saved registers at `-0x10..-0x04`, the
return address at the entry ESP and the argument word above it; on a miss path
only the `-0x18` site, the record word, the saved registers and the two words at
and above the entry ESP, so `-0x20` and `-0x1c` keep the sentinel.
`FUN_004602e0` writes six slots on its gate path (the `0x420290` return address at
`entry ESP - 0x18`, the record word at `-0x14`, `EDI`, `EBX`, `ESI` and `EBP` at
`-0x10..-0x04`) and four on its clear path (the return address at `entry ESP -
0x10`, the record word at `-0x0c`, `ESI` and `EBP` at `-0x08` and `-0x04`), plus
the return address and the argument word at and above the entry ESP. The 0x40
bytes of the record at `SP_INIT - 0x1000`, planted the same way with 0x10
sentinel bytes on each side, are watched too: the three helpers write `+0x18` and
`+0x1c` on their paths and nothing else in the block. The globals
`DAT_007a524c`, `DAT_007a5248`, `DAT_007a5250`, `DAT_007a5258` and
`DAT_007a525c` are planted with the sentinel (`DAT_007a5248` with the case's gate
word for `FUN_004602e0`, `DAT_007a2858` and `DAT_007a285c` with the case's two
words for `FUN_004603e0`, which reads neither), read after the call and before
they are restored, and `DAT_007a2858` and `DAT_007a285c` are read, not written,
by the two helpers that test the rectangles. The registers kept are
`EBP`, `EBX`, `ESI` and `EDI` and `EAX`. Five callees are hooked: `0x468730` and
`0x468740` with 0 stack words, `0x4b9a00` with the 3 it pops, `0x44da70` with 0
and `0x420290` with the 1 it pops; each answers one word of the case, and the
slots of a spec say which word is which call, so a moved call is a different
event. `--mutation-check` plants one defect at a time in the model. `d2d` has no
counterpart of these functions.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_EDX, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
CURSOR_X = 0x468730          # the cursor x, a plain RET
CURSOR_Y = 0x468740          # the cursor y, a plain RET
SOUND = 0x4B9A00             # the sound start: ECX the id, three stack words popped
CLEAR = 0x44DA70             # the clear clicks, a plain RET
BREAK = 0x420290             # the record's thunk: one stack word popped
BASE = 0x7A2858              # DAT_007a2858, the rectangles' left is added to it
TOP = 0x7A285C               # DAT_007a285c, subtracted from the bottom
FLAG_A = 0x7A524C            # 1 when FUN_004601f0 hits the first rectangle
FLAG_SHARED = 0x7A5248       # 1 on either hit of FUN_004601f0, the gate of FUN_004602e0
FLAG_B = 0x7A5250            # 1 when FUN_004601f0 hits the second rectangle
FLAG_C = 0x7A5258            # 1 when FUN_004602e0 hits the first rectangle
FLAG_D = 0x7A525C            # 1 when FUN_004602e0 hits the second rectangle
X_OFFSETS = (0xCE, 0x152)    # the two rectangles' left edges
WIDTH = 0x60                 # their width, the upper bound included
COLOUR = 0x136               # 0x136 - DAT_007a285c is their bottom edge
BAND = 0x20                  # and their top is that less 0x20
SOUND_ID = 4
RECORD_FIELD = 0x18          # the record's flag word, 1 on both paths
RECORD_SECOND = 0x1C         # the record's second word, 0 on both paths
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8      # emu.call pushes RET_MAGIC and the one stack word
ESP_AFTER_RET = ENTRY_ESP + 8
RECORD = SP_INIT - 0x1000    # the click record, out of the frame's way
RECORD_WORDS = 0x40 // 4
RECORD_BLOCK = RECORD - 0x10
RECORD_BLOCK_WORDS = RECORD_WORDS + 8
SAVED_EBP = 0x44444444
SAVED_EBX = 0x33333333
SAVED_ESI = 0x22222222
SAVED_EDI = 0x55555555
IN_EAX = 0x12345678
ENDS = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)


def signed(value):
    """A dword read as a signed word, which the JL and the JG do."""
    return value - 0x100000000 if value >= 0x80000000 else value


def rectangles(base, mutation=None):
    """The four bounds of the two rectangles, as the disassembly computes them."""
    offs = X_OFFSETS
    if mutation == "x_offsets_swapped":
        offs = (X_OFFSETS[1], X_OFFSETS[0])               # bug: the two LEAs swapped
    elif mutation == "x_offset_sibling":
        offs = (0xBC, 0x1BC)                               # bug: a sibling's offsets
    left = ((base + offs[0]) & M32, (base + offs[1]) & M32)
    width = WIDTH
    if mutation == "width_sibling":
        width = 0x50                                       # bug: a sibling's width
    elif mutation == "width_dropped":
        width = 0                                          # bug: the ADD EDI,0x60 dropped
    return left, ((left[0] + width) & M32, (left[1] + width) & M32)


def band(top, base=0, mutation=None):
    """0x136 - DAT_007a285c and that less 0x20."""
    bottom = (COLOUR - top) & M32
    if mutation == "colour_no_top":
        bottom = COLOUR                                    # bug: the global not read
    elif mutation == "colour_sign_dropped":
        bottom = (COLOUR + top) & M32                      # bug: the SUB read as an ADD
    elif mutation == "colour_from_base":
        bottom = (COLOUR - base) & M32                     # bug: the wrong global
    elif mutation == "colour_sibling":
        bottom = (0x13E - top) & M32                       # bug: the sibling's constant
    upper = (bottom - BAND) & M32
    if mutation == "band_dropped":
        upper = bottom                                     # bug: the LEA's -0x20 dropped
    elif mutation == "band_sibling":
        upper = (bottom - 0x1C) & M32                      # bug: a sibling's band
    return bottom, upper


def inside(x, y, edge, far, low, high, mutation=None):
    """The four signed tests of one rectangle."""
    first = signed(x) >= signed(edge)
    second = signed(x) <= signed(far)
    third = signed(y) >= signed(low)
    fourth = signed(y) <= signed(high)
    if mutation == "x_lower_dropped":
        first = True                                       # bug: the JL not taken
    elif mutation == "x_upper_dropped":
        second = True                                      # bug: the JG not taken
    elif mutation == "y_lower_dropped":
        third = True                                       # bug: the JL not taken
    elif mutation == "y_upper_dropped":
        fourth = True                                      # bug: the JG not taken
    elif mutation == "x_test_inverted":
        first, second = not second, not first              # bug: the two read swapped
    return first and second and third and fourth


def cursor_rows(base, top, extra=()):
    """Cursor pairs on both sides of each of the four tests, inclusive, over pairs
    of globals that reach the ends of the dword and wrap the second rectangle's
    right edge. Each pair is the x and y of one rectangle."""
    (left, other), (right, _) = rectangles(base)
    bottom, upper = band(top)
    rows = (
        (left, bottom, other, bottom),                  # inside the first
        ((left - 1) & M32, bottom, other, bottom),      # one below its left
        (right, bottom, other, bottom),                 # on its right bound
        ((right + 1) & M32, bottom, other, bottom),     # one above it
        (left, (bottom + 1) & M32, other, bottom),      # above the bottom
        (left, upper, other, bottom),                   # on its top bound
        (left, (upper - 1) & M32, other, bottom),       # below the top
        ((other - 1) & M32, bottom, other, bottom),     # miss the first, hit the second
        ((right + 1) & M32, bottom, (other - 1) & M32, bottom),  # miss both
    )
    if extra:
        # FUN_004602e0 tests the second rectangle whatever the first did, so a
        # hit of one alone and a hit of both are worth a pair of their own.
        rows += (
            (left, bottom, (right + 1) & M32, bottom),          # the first alone
            ((other - 1) & M32, bottom, left, bottom),          # the second alone
            (right, bottom, (other + WIDTH) & M32, bottom),     # both on their bound
        )
    return rows


def hit_fixtures():
    """FUN_004601f0: the second rectangle is tried only on a miss of the first, so
    the pairs that hit the first leave its own pair unused."""
    cases = []
    for base, top in ((0x100, 0), (0, 0), (1, 1), (0x7FFFFFFF, 0x80000000),
                      (0x80000000, 0x136), (0xFFFFFFFF, 0xFFFFFFFF), (0x300, 0x137),
                      (0xFFFFFEA0, 0x136), (0xFFFFFE4E, 0)):
        cases += tuple(((base, top), cursor + (0x0C0C0004, 0x0C0C0005, 0x0C0C0006))
                       for cursor in cursor_rows(base, top))
    return tuple(cases)


def gate_fixtures():
    """FUN_004602e0: the same pairs with the gate at 0 and non-zero, and three
    pairs of its own, since both rectangles are tested whatever the first does."""
    cases = []
    for base, top in ((0x100, 0), (0, 0), (1, 1), (0x7FFFFFFF, 0x80000000),
                      (0x80000000, 0x136), (0xFFFFFFFF, 0xFFFFFFFF), (0x300, 0x137),
                      (0xFFFFFEA0, 0x136), (0xFFFFFE4E, 0)):
        rows = cursor_rows(base, top, True)
        cases += tuple(((base, top, gate), cursor + (0x0C0C0004, 0x0C0C0005))
                       for cursor in rows for gate in (0, 1))
    return tuple(cases)


def random_case(rng, spec):
    """The cursor lands inside a rectangle most of the time and outside the rest,
    so both arms are reached, the two globals run over the ends of the dword now
    and then, and the gate is non-zero four times in five. x is drawn inside as
    left + 0..WIDTH and y as bottom - 0..BAND, the 0x60-wide and 0x20-high bands
    the two rectangle tests bound, so three draws in four aim inside on each
    axis; over the random globals about three cases in five land inside the first
    rectangle and about two in five inside both."""
    base = rng.choice(ENDS) if rng.getrandbits(3) == 0 else rng.getrandbits(32)
    top = rng.choice(ENDS) if rng.getrandbits(3) == 0 else rng.getrandbits(32)
    bottom, _ = band(top)
    (left, other), _ = rectangles(base)

    def cursor_x(left_edge):
        if rng.getrandbits(4) < 12:
            return (left_edge + rng.randint(0, WIDTH)) & M32  # inside, bounds included
        if rng.getrandbits(2) == 0:
            return rng.choice(ENDS)
        return (left_edge + rng.choice((-1, 1, WIDTH + 1, 0x80))) & M32

    def cursor_y(bottom):
        """The band runs from bottom - BAND to bottom, both bounds included."""
        if rng.getrandbits(4) < 12:
            return (bottom - rng.randint(0, BAND)) & M32      # inside, bounds included
        if rng.getrandbits(2) == 0:
            return rng.choice(ENDS)
        return (bottom + rng.choice((-1, 1, BAND + 1, 0x80))) & M32

    answers = tuple(rng.getrandbits(32) for _ in range(7))
    answers = ((cursor_x(left), cursor_y(bottom), cursor_x(other),
                cursor_y(bottom)) + answers[4:])
    if spec.name != "frame_click_gate":
        return (base, top), answers
    gate = rng.choice(ENDS) if rng.getrandbits(3) == 0 else rng.getrandbits(32)
    return (base, top, gate), answers


class Rig:
    """One emulator with the globals, the frame and the record planted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.saved_globals = tuple(self.machine.r32(address)
                                   for address in (BASE, TOP, FLAG_A, FLAG_SHARED,
                                                   FLAG_B, FLAG_C, FLAG_D))
        self.x_calls = ()
        self.y_calls = ()
        self.sounds = ()
        self.clears = ()
        self.breaks = ()
        self.answers = ()
        self.slots = {}
        self.machine.hook(CURSOR_X, self.on_cursor_x, 0)
        self.machine.hook(CURSOR_Y, self.on_cursor_y, 0)
        self.machine.hook(SOUND, self.on_sound, 3)
        self.machine.hook(CLEAR, self.on_clear, 0)
        self.machine.hook(BREAK, self.on_break, 1)

    def on_cursor_x(self, e):
        """0x468730: records the return address it is entered with and answers one
        word of the case per call."""
        answer = self.answers[2 * len(self.x_calls)]
        self.x_calls += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)), answer),)
        return answer

    def on_cursor_y(self, e):
        """0x468740: as above, on the odd answer slots."""
        answer = self.answers[2 * len(self.y_calls) + 1]
        self.y_calls += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)), answer),)
        return answer

    def on_sound(self, e):
        """0x4b9a00: records the return address it is entered with, ECX, EDX and
        the three words it takes, and answers the sound slot."""
        self.sounds += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)),
                         e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                         e.arg(0), e.arg(1), e.arg(2)),)
        return self.answers[self.slots["sound"]]

    def on_clear(self, e):
        """0x44da70: records the return address it is entered with and answers the
        clear-clicks slot."""
        answer = self.answers[self.slots["clear"]]
        self.clears += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)), answer),)
        return answer

    def on_break(self, e):
        """0x420290: records the return address it is entered with and the word it
        takes, and answers the record slot."""
        self.breaks += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)), e.arg(0)),)
        return self.answers[self.slots["break"]]

    def run(self, spec, case, answers):
        """Plant the globals, the sentinel frame and the sentinel record, call the
        traced function once and return what it wrote and left behind."""
        machine = self.machine
        planted = spec.plant(case)
        for address, value in planted:
            machine.w32(address, value)
        for address in spec.planted_sentinels:
            machine.w32(address, SENTINEL)
        machine.mu.mem_write(spec.frame_low, struct.pack("<%dI" % spec.frame_words,
                                                         *([SENTINEL] * spec.frame_words)))
        machine.mu.mem_write(RECORD_BLOCK,
                             struct.pack("<%dI" % RECORD_BLOCK_WORDS,
                                         *([SENTINEL] * RECORD_BLOCK_WORDS)))
        self.x_calls = ()
        self.y_calls = ()
        self.sounds = ()
        self.clears = ()
        self.breaks = ()
        self.answers = answers
        self.slots = spec.slots
        machine.call(spec.addr, RECORD, ecx=0x99999999, edx=0x88888888,
                     regs=dict(ebp=SAVED_EBP, ebx=SAVED_EBX, esi=SAVED_ESI,
                               edi=SAVED_EDI, eax=IN_EAX),
                     limit=CALL_LIMIT)
        left = tuple(machine.r32(address) for address in spec.watched)
        for address, value in zip((BASE, TOP, FLAG_A, FLAG_SHARED, FLAG_B, FLAG_C,
                                   FLAG_D), self.saved_globals, strict=True):
            machine.w32(address, value)
        return {
            "frame": machine.read(spec.frame_low, spec.frame_words * 4),
            "record": machine.read(RECORD_BLOCK, RECORD_BLOCK_WORDS * 4),
            "x_calls": self.x_calls,
            "y_calls": self.y_calls,
            "sounds": self.sounds,
            "clears": self.clears,
            "breaks": self.breaks,
            "left": left,
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
        }


class Spec:
    """One traced function: its address, the answer slots of its callees, the
    globals it plants and reads, and the window of the stack it is run over."""

    def __init__(self, addr, name, slots, plant, sentinels, watched,
                 frame_low, frame_words, fixtures, mutations, plan):
        self.addr = addr
        self.name = name
        self.slots = slots
        self.plant = plant
        self.planted_sentinels = sentinels
        self.watched = watched
        self.frame_low = frame_low
        self.frame_words = frame_words
        self.fixtures = fixtures
        self.mutations = mutations
        self.plan = plan


FRAME_HIT_LOW = ENTRY_ESP - 0x40
FRAME_HIT_WORDS = 0x80 // 4
FRAME_GATE_LOW = ENTRY_ESP - 0x30
FRAME_GATE_WORDS = 0x40 // 4

# FUN_004601f0: the sound call, the thunk call and the clear clicks
I_SOUND_SITE = (0x40 - 0x20) // 4      # the sound call's return address
I_ZERO = I_SOUND_SITE + 1              # its last stack word, 0 on a hit
I_BREAK_SITE = I_ZERO + 1              # the 0x420290 return address
I_PUSHED = I_BREAK_SITE + 1            # the record word pushed for it
I_EDI = (0x40 - 0x10) // 4
I_ESI = I_EDI + 1
I_EBX = I_ESI + 1
I_EBP = I_EBX + 1
I_RET = I_EBP + 1                      # the entry ESP itself
I_ARG = I_RET + 1                      # the record word above it
SITE_SOUND = 0x460250                  # the return address of the sound call
SITE_BREAK_HIT = 0x460263              # the return address of 0x420290 on the hit path
SITE_BREAK_MISS = 0x4602CC             # the same on the miss path
SITE_CLEAR = 0x4602B5                  # the return address of the clear clicks
SITE_CURSOR_HIT = (0x460212, 0x460219)     # the first rectangle's cursor calls
SITE_CURSOR_MISS = (0x460286, 0x46028D)    # the second rectangle's

# FUN_004602e0: the same window, six slots on the gate path and four on the clear
G_I_BREAK_SITE = (0x30 - 0x18) // 4    # the 0x420290 return address, gate path
G_I_PUSHED = G_I_BREAK_SITE + 1        # the record word it pushes
G_I_CLEAR_SITE = (0x30 - 0x10) // 4    # the same call, entered with two pushes
G_I_CLEAR_PUSHED = G_I_CLEAR_SITE + 1
G_I_EDI = G_I_PUSHED + 1               # EDI, EBX, ESI and EBP from the gate path
G_I_EBX = G_I_EDI + 1
G_I_ESI = G_I_EBX + 1
G_I_EBP = G_I_ESI + 1
G_I_RET = G_I_EBP + 1
G_I_ARG = G_I_RET + 1
SITE_CURSOR_GATE = (0x46031C, 0x460323, 0x460369, 0x460370)   # the four cursor calls
SITE_BREAK_GATE = 0x4603B1             # the return address of the thunk, gate path
SITE_BREAK_CLEAR = 0x4603D0            # the same on the clear path
SITE_CLEAR_GATE = 0x4603BD             # the return address of the clear clicks

# FUN_004603e0: one push, so five slots in a 0x30-byte window
FRAME_RESET_LOW = ENTRY_ESP - 0x20
FRAME_RESET_WORDS = 0x30 // 4
R_I_BREAK_SITE = (0x20 - 0x0C) // 4    # the 0x420290 return address
R_I_PUSHED = R_I_BREAK_SITE + 1        # the record word it pushes
R_I_EBP = R_I_PUSHED + 1               # EBP, the register it pushes
R_I_RET = R_I_EBP + 1
R_I_ARG = R_I_RET + 1
SITE_BREAK_RESET = 0x460413            # the return address of the thunk
SITE_CLEAR_RESET = 0x4603FC            # the return address of the clear clicks


def hit_plan(case, answers, mutation=None):
    """What FUN_004601f0 should do and leave behind, from the disassembly and the
    case's inputs alone, before any call runs."""
    base, top = case
    x1, y1, x2, y2 = answers[0], answers[1], answers[2], answers[3]
    (left, other), (right, right_b) = rectangles(base, mutation)
    bottom, upper = band(top, base, mutation)
    hit_a = inside(x1, y1, left, right, upper, bottom, mutation)
    hit_b = inside(x2, y2, other, right_b, upper, bottom, mutation)
    if mutation == "second_skipped":
        hit_b = False                                       # bug: the second not tried
    elif mutation == "second_bounds_first":
        hit_b = inside(x2, y2, left, right, upper, bottom)  # bug: the first's bounds
    if hit_a:
        flags = (1 if mutation != "flag_a_dropped" else SENTINEL,
                 1 if mutation != "flag_shared_dropped" else SENTINEL, SENTINEL)
        if mutation == "flag_a_is_b":
            flags = (SENTINEL, 1, 1)                        # bug: the wrong global
        elif mutation == "flag_a_zero":
            flags = (0, 1, SENTINEL)                        # bug: 0 stored
        path = "hit"
    elif hit_b:
        flags = (SENTINEL,
                 1 if mutation != "flag_shared_dropped" else SENTINEL,
                 1 if mutation != "flag_b_dropped" else SENTINEL)
        if mutation == "flag_shared_zero":
            flags = (SENTINEL, 0, 1)                        # bug: 0 stored
        path = "hit"
    else:
        flags = (SENTINEL, SENTINEL, SENTINEL)
        if mutation == "flags_written_on_miss":
            flags = (SENTINEL, 1, SENTINEL)                 # bug: the shared word stored
        path = "miss"
    # the first rectangle reads the cursor once, the second only on a miss
    x_sites = SITE_CURSOR_HIT[:1] + ((SITE_CURSOR_MISS[0],) if not hit_a else ())
    y_sites = SITE_CURSOR_HIT[1:] + ((SITE_CURSOR_MISS[1],) if not hit_a else ())
    if mutation == "cursor_site_sibling":
        y_sites = (SITE_CURSOR_HIT[1],) * len(y_sites)   # bug: another call's site
    x_calls = tuple((site, answers[2 * index]) for index, site in enumerate(x_sites))
    y_calls = tuple((site, answers[2 * index + 1]) for index, site in enumerate(y_sites))
    sounds, clears = (), ()
    clear = ((SITE_CLEAR, answers[5]),)
    if path == "hit":
        words = (0, 0, 0)
        if mutation == "sound_words_one":
            words = (1, 1, 1)                               # bug: the pushes not 0
        sound_id = SOUND_ID
        if mutation == "sound_id_zero":
            sound_id = 0                                    # bug: the id dropped
        elif mutation == "sound_id_sibling":
            sound_id = 5                                    # bug: a sibling's id
        sounds = ((SITE_SOUND, sound_id, 0) + words,)
        if mutation == "sound_call_dropped":
            sounds = ()                                     # bug: no sound predicted
        if mutation == "sound_site_sibling":
            sounds = ((SITE_CLEAR, sound_id, 0) + words,)   # bug: another call's site
    else:
        clears = clear
        if mutation == "clear_call_dropped":
            clears = ()                                     # bug: no clear predicted
    if mutation == "clear_call_predicted":
        clears = clear                                      # bug: a call that is not made
    if mutation == "break_call_dropped":
        breaks = ()                                         # bug: no thunk predicted
    else:
        site = SITE_BREAK_HIT if path == "hit" else SITE_BREAK_MISS
        if mutation == "break_site_sibling":
            site = SITE_BREAK_MISS if path == "hit" else SITE_BREAK_HIT
        word = RECORD
        if mutation == "break_word_dropped":
            word = SENTINEL                                 # bug: the word not pushed
        breaks = ((site, word),)
    record = [SENTINEL] * RECORD_BLOCK_WORDS
    slot = (RECORD - RECORD_BLOCK) // 4

    def store(field, value):
        """One dword of the record block, which starts 0x10 below the record."""
        record[slot + field // 4] = value

    value = 1
    if mutation == "record_field_zero":
        value = 0                                           # bug: 0 stored
    elif mutation == "record_field_from_sound":
        value = answers[4]                                  # bug: another call's word
    if mutation == "record_field_dropped":
        pass                                                # bug: the store dropped
    else:
        store(RECORD_FIELD, value)
    if mutation == "record_second_dropped":
        pass                                                # bug: the store dropped
    elif mutation == "record_second_one":
        store(RECORD_SECOND, 1)                             # bug: 1 stored
    else:
        store(RECORD_SECOND, 0)
    frame_words = [SENTINEL] * FRAME_HIT_WORDS
    if path == "hit":
        frame_words[I_SOUND_SITE] = (SENTINEL if mutation == "sound_site_dropped"
                                     else SITE_SOUND)
        frame_words[I_ZERO] = SENTINEL if mutation == "push_zero_dropped" else 0
    frame_words[I_BREAK_SITE] = (SENTINEL if mutation == "site_dropped"
                                 else breaks[0][0] if breaks else SENTINEL)
    frame_words[I_PUSHED] = SENTINEL if mutation == "break_word_dropped" else RECORD
    frame_words[I_EDI] = SENTINEL if mutation == "edi_not_stored" else SAVED_EDI
    frame_words[I_ESI] = SENTINEL if mutation == "esi_not_stored" else SAVED_ESI
    frame_words[I_EBX] = SENTINEL if mutation == "ebx_not_stored" else SAVED_EBX
    frame_words[I_EBP] = SENTINEL if mutation == "ebp_not_stored" else SAVED_EBP
    frame_words[I_RET] = emu.RET_MAGIC
    frame_words[I_ARG] = SENTINEL if mutation == "arg_word_dropped" else RECORD
    if mutation == "record_pointer_off":
        record = [SENTINEL] * RECORD_BLOCK_WORDS            # bug: the wrong pointer
        store(RECORD_FIELD + 4, value)
    eax = answers[6]
    if mutation == "returned_zero":
        eax = 0                                             # bug: EAX cleared
    elif mutation == "returned_incoming":
        eax = IN_EAX                                        # bug: EAX left alone
    elif mutation == "returned_clear":
        eax = answers[5]                                    # bug: another callee's word
    elif mutation == "returned_sound":
        eax = answers[4]                                    # bug: another call's word
    esp = ESP_AFTER_RET
    if mutation == "esp_ret_plain":
        esp = ESP_AFTER_RET - 4                             # bug: the ret 4 read as a RET
    elif mutation == "esp_ret_cleans_two":
        esp = ESP_AFTER_RET + 4                             # bug: two words cleaned
    return {
        "frame": struct.pack("<%dI" % FRAME_HIT_WORDS, *frame_words),
        "record": struct.pack("<%dI" % RECORD_BLOCK_WORDS, *record),
        "x_calls": x_calls,
        "y_calls": y_calls,
        "sounds": sounds,
        "clears": clears,
        "breaks": breaks,
        "left": (base, top) + flags,
        "esp": esp,
        "eax": eax,
        "ebp": 0 if mutation == "ebp_not_restored" else SAVED_EBP,
        "ebx": 0 if mutation == "ebx_not_restored" else SAVED_EBX,
        "esi": 0 if mutation == "esi_not_restored" else SAVED_ESI,
        "edi": 0 if mutation == "edi_not_restored" else SAVED_EDI,
    }


def gate_plan(case, answers, mutation=None):
    """What FUN_004602e0 should do and leave behind, from the disassembly and the
    case's inputs alone, before any call runs."""
    base, top, gate = case
    x1, y1, x2, y2 = answers[0], answers[1], answers[2], answers[3]
    (left, other), (right, right_b) = rectangles(base, mutation)
    bottom, upper = band(top, base, mutation)
    if mutation == "gate_inverted":
        taken = not gate                                    # bug: the JZ read the other way
    elif mutation == "gate_from_sibling":
        taken = SENTINEL                                     # bug: the wrong global read
    else:
        taken = gate
    cleared = (0 if mutation != "entry_zero_dropped" else SENTINEL,
               0 if mutation != "entry_zero_dropped" else SENTINEL)
    if mutation == "entry_zero_one":
        cleared = (1, 1)                                     # bug: 1 stored
    elif mutation == "entry_zero_from_gate":
        cleared = (gate, gate)                               # bug: the gate stored
    hit_a = hit_b = False
    path = "gate"
    if taken:
        hit_a = inside(x1, y1, left, right, upper, bottom, mutation)
        hit_b = inside(x2, y2, other, right_b, upper, bottom, mutation)
        if mutation == "second_skipped":
            hit_b = False                                    # bug: the sibling's short circuit
        elif mutation == "second_bounds_first":
            hit_b = inside(x2, y2, left, right, upper, bottom)  # bug: the first's bounds
        elif mutation == "second_on_miss_only":
            hit_b = False if hit_a else hit_b                # bug: the sibling's order
    else:
        path = "clear"
    flag_c = 1 if hit_a else SENTINEL
    flag_d = 1 if hit_b else SENTINEL
    if mutation == "flag_c_dropped":
        flag_c = SENTINEL                                    # bug: the store dropped
    elif mutation == "flag_c_zero":
        flag_c = 0 if hit_a else SENTINEL                    # bug: 0 stored
    elif mutation == "flag_c_is_d":
        flag_c, flag_d = SENTINEL, 1 if hit_a else SENTINEL  # bug: the wrong global
    elif mutation == "flag_c_written_on_miss":
        flag_c = 1                                           # bug: stored whatever
    if mutation == "flag_d_dropped":
        flag_d = SENTINEL                                    # bug: the store dropped
    elif mutation == "flag_d_zero":
        flag_d = 0 if hit_b else SENTINEL                    # bug: 0 stored
    elif mutation == "flag_d_is_c":
        flag_d, flag_c = SENTINEL, 1 if hit_b else SENTINEL  # bug: the wrong global
    shared = 0 if (hit_a or hit_b) else gate
    if mutation == "flag_shared_dropped":
        shared = gate                                       # bug: the store dropped
    elif mutation == "flag_shared_one":
        shared = 1 if (hit_a or hit_b) else gate             # bug: 1 stored
    elif mutation == "flag_shared_zero":
        shared = 0                                           # bug: stored on a miss
    x_sites = SITE_CURSOR_GATE if taken else ()
    if mutation == "cursor_site_sibling":
        x_sites = tuple(site + 5 for site in x_sites)        # bug: another call's site
    x_calls = tuple((site, answers[2 * index]) for index, site in enumerate(x_sites[::2]))
    y_calls = tuple((site, answers[2 * index + 1])
                    for index, site in enumerate(x_sites[1::2]))
    if mutation == "cursor_call_dropped":
        x_calls, y_calls = (), ()                            # bug: no cursor call predicted
    clears = ()
    site_clear = SITE_CLEAR_GATE
    if mutation == "clear_site_sibling":
        site_clear = SITE_BREAK_CLEAR                        # bug: the thunk's site
    if path == "clear":
        clears = ((site_clear, answers[4]),)
        if mutation == "clear_call_dropped":
            clears = ()                                      # bug: no clear predicted
    if mutation == "clear_call_predicted":
        clears = ((site_clear, answers[4]),)                 # bug: a call not made
    site = SITE_BREAK_GATE if path == "gate" else SITE_BREAK_CLEAR
    if mutation == "break_site_sibling":
        site = SITE_BREAK_CLEAR if path == "gate" else SITE_BREAK_GATE
    word = RECORD
    if mutation == "break_word_dropped":
        word = SENTINEL                                      # bug: the word not pushed
    breaks = () if mutation == "break_call_dropped" else ((site, word),)
    record = [SENTINEL] * RECORD_BLOCK_WORDS
    slot = (RECORD - RECORD_BLOCK) // 4

    def store(field, value):
        """One dword of the record block, which starts 0x10 below the record."""
        record[slot + field // 4] = value

    value = 1
    if mutation == "record_field_zero":
        value = 0                                            # bug: 0 stored
    elif mutation == "record_field_from_clear":
        value = answers[4]                                   # bug: another call's word
    if mutation == "record_field_dropped":
        pass                                                 # bug: the store dropped
    else:
        store(RECORD_FIELD, value)
    if mutation == "record_second_dropped":
        pass                                                 # bug: the store dropped
    elif mutation == "record_second_one":
        store(RECORD_SECOND, 1)                              # bug: 1 stored
    else:
        store(RECORD_SECOND, 0)
    frame_words = [SENTINEL] * FRAME_GATE_WORDS
    if path == "gate":
        frame_words[G_I_BREAK_SITE] = (SENTINEL if mutation == "site_dropped" else site)
        frame_words[G_I_PUSHED] = SENTINEL if mutation == "break_word_dropped" else RECORD
        frame_words[G_I_EDI] = SENTINEL if mutation == "edi_not_stored" else SAVED_EDI
        frame_words[G_I_EBX] = SENTINEL if mutation == "ebx_not_stored" else SAVED_EBX
        frame_words[G_I_ESI] = SENTINEL if mutation == "esi_not_stored" else SAVED_ESI
        frame_words[G_I_EBP] = SENTINEL if mutation == "ebp_not_stored" else SAVED_EBP
    else:
        frame_words[G_I_CLEAR_SITE] = SENTINEL if mutation == "site_dropped" else site
        frame_words[G_I_CLEAR_PUSHED] = (SENTINEL if mutation == "break_word_dropped"
                                         else RECORD)
        frame_words[G_I_ESI] = SENTINEL if mutation == "esi_not_stored" else SAVED_ESI
        frame_words[G_I_EBP] = SENTINEL if mutation == "ebp_not_stored" else SAVED_EBP
    frame_words[G_I_RET] = emu.RET_MAGIC
    frame_words[G_I_ARG] = SENTINEL if mutation == "arg_word_dropped" else RECORD
    if mutation == "record_pointer_off":
        record = [SENTINEL] * RECORD_BLOCK_WORDS             # bug: the wrong pointer
        store(RECORD_FIELD + 4, value)
    eax = answers[5]
    if mutation == "returned_zero":
        eax = 0                                              # bug: EAX cleared
    elif mutation == "returned_incoming":
        eax = IN_EAX                                         # bug: EAX left alone
    elif mutation == "returned_clear":
        eax = answers[4]                                     # bug: another callee's word
    elif mutation == "returned_gate":
        eax = gate                                           # bug: the gate returned
    esp = ESP_AFTER_RET
    if mutation == "esp_ret_plain":
        esp = ESP_AFTER_RET - 4                              # bug: the ret 4 read as a RET
    elif mutation == "esp_ret_cleans_two":
        esp = ESP_AFTER_RET + 4                              # bug: two words cleaned
    return {
        "frame": struct.pack("<%dI" % FRAME_GATE_WORDS, *frame_words),
        "record": struct.pack("<%dI" % RECORD_BLOCK_WORDS, *record),
        "x_calls": x_calls,
        "y_calls": y_calls,
        "sounds": (),
        "clears": clears,
        "breaks": breaks,
        "left": (base, top, cleared[0], shared, cleared[1], flag_c, flag_d),
        "esp": esp,
        "eax": eax,
        "ebp": 0 if mutation == "ebp_not_restored" else SAVED_EBP,
        "ebx": answers[4] if mutation == "ebx_from_answer" else SAVED_EBX,
        "esi": 0 if mutation == "esi_not_restored" else SAVED_ESI,
        "edi": answers[5] if mutation == "edi_from_answer" else SAVED_EDI,
    }


def reset_fixtures():
    """FUN_004603e0 holds no test, so the fixed cases enumerate the two globals it
    must leave alone over the ends of the dword against three pairs of answer
    words, and the random cases then run over the whole dword."""
    answers = ((0x0C0C0004, 0x0C0C0005), (0, 0xFFFFFFFF), (0x7FFFFFFF, 0x80000000))
    return tuple(((base, top), pair) for base in ENDS for top in ENDS
                 for pair in answers)


def reset_plan(case, answers, mutation=None):
    """What FUN_004603e0 should do and leave behind, from the disassembly and the
    case's inputs alone, before any call runs."""
    base, top = case
    flag_c = 1 if mutation != "flag_c_dropped" else SENTINEL   # 1 at DAT_007a5258
    shared = 0 if mutation != "flag_shared_dropped" else SENTINEL
    if mutation == "flag_c_zero":
        flag_c = 0                                              # bug: 0 stored
    elif mutation == "flag_c_is_shared":
        flag_c, shared = SENTINEL, 1                            # bug: the wrong global
    elif mutation == "flag_shared_one":
        shared = 1                                              # bug: 1 stored
    elif mutation == "flag_shared_from_c":
        shared = flag_c                                         # bug: the other word
    flag_a = 0 if mutation == "flag_a_written" else SENTINEL    # bug: a sibling's word
    clears = ((SITE_CLEAR_RESET, answers[0]),)
    if mutation == "clear_call_dropped":
        clears = ()                                             # bug: no clear predicted
    if mutation == "clear_call_predicted":
        clears = ((SITE_BREAK_RESET, answers[0]),)              # bug: the thunk's site
    site = SITE_BREAK_RESET
    if mutation == "break_site_sibling":
        site = SITE_CLEAR_GATE                                  # bug: another call's site
    word = RECORD
    if mutation == "break_word_dropped":
        word = SENTINEL                                         # bug: the word not pushed
    breaks = () if mutation == "break_call_dropped" else ((site, word),)
    record = [SENTINEL] * RECORD_BLOCK_WORDS
    slot = (RECORD - RECORD_BLOCK) // 4

    def store(field, value):
        """One dword of the record block, which starts 0x10 below the record."""
        record[slot + field // 4] = value

    value = 1
    if mutation == "record_field_zero":
        value = 0                                               # bug: 0 stored
    elif mutation == "record_field_from_clear":
        value = answers[0]                                      # bug: another call's word
    if mutation == "record_field_dropped":
        pass                                                    # bug: the store dropped
    else:
        store(RECORD_FIELD, value)
    if mutation == "record_second_dropped":
        pass                                                    # bug: the store dropped
    elif mutation == "record_second_one":
        store(RECORD_SECOND, 1)                                 # bug: 1 stored
    else:
        store(RECORD_SECOND, 0)
    frame_words = [SENTINEL] * FRAME_RESET_WORDS
    frame_words[R_I_BREAK_SITE] = SENTINEL if mutation == "site_dropped" else site
    frame_words[R_I_PUSHED] = SENTINEL if mutation == "break_word_dropped" else RECORD
    frame_words[R_I_EBP] = SENTINEL if mutation == "ebp_not_stored" else SAVED_EBP
    frame_words[R_I_RET] = emu.RET_MAGIC
    frame_words[R_I_ARG] = SENTINEL if mutation == "arg_word_dropped" else RECORD
    if mutation == "record_pointer_off":
        record = [SENTINEL] * RECORD_BLOCK_WORDS                # bug: the wrong pointer
        store(RECORD_FIELD + 4, value)
    eax = answers[1]
    if mutation == "returned_zero":
        eax = 0                                                 # bug: EAX cleared
    elif mutation == "returned_incoming":
        eax = IN_EAX                                            # bug: EAX left alone
    elif mutation == "returned_clear":
        eax = answers[0]                                        # bug: another callee's word
    esp = ESP_AFTER_RET
    if mutation == "esp_ret_plain":
        esp = ESP_AFTER_RET - 4                                 # bug: the ret 4 read as a RET
    elif mutation == "esp_ret_cleans_two":
        esp = ESP_AFTER_RET + 4                                 # bug: two words cleaned
    return {
        "frame": struct.pack("<%dI" % FRAME_RESET_WORDS, *frame_words),
        "record": struct.pack("<%dI" % RECORD_BLOCK_WORDS, *record),
        "x_calls": (),
        "y_calls": (),
        "sounds": (),
        "clears": clears,
        "breaks": breaks,
        "left": (base, top, flag_a, shared, SENTINEL, flag_c, SENTINEL),
        "esp": esp,
        "eax": eax,
        "ebp": 0 if mutation == "ebp_not_restored" else SAVED_EBP,
        "ebx": answers[0] if mutation == "ebx_from_answer" else SAVED_EBX,
        "esi": 0 if mutation == "esi_not_restored" else SAVED_ESI,
        "edi": 0 if mutation == "edi_not_restored" else SAVED_EDI,
    }


HIT_MUTATIONS = (
    "x_lower_dropped", "x_upper_dropped", "y_lower_dropped", "y_upper_dropped",
    "x_test_inverted", "width_sibling", "width_dropped", "x_offsets_swapped",
    "x_offset_sibling", "second_skipped", "second_bounds_first", "colour_no_top",
    "colour_sign_dropped", "colour_from_base", "colour_sibling", "band_dropped",
    "band_sibling", "flag_a_dropped", "flag_a_zero", "flag_a_is_b",
    "flag_b_dropped", "flag_shared_dropped", "flag_shared_zero",
    "flags_written_on_miss", "cursor_site_sibling", "sound_call_dropped",
    "sound_id_zero", "sound_id_sibling", "sound_words_one", "sound_site_sibling",
    "sound_site_dropped", "clear_call_dropped", "clear_call_predicted",
    "break_call_dropped", "break_site_sibling", "break_word_dropped",
    "record_field_dropped", "record_field_zero", "record_field_from_sound",
    "record_second_dropped", "record_second_one", "record_pointer_off",
    "push_zero_dropped", "site_dropped", "returned_zero", "returned_incoming",
    "returned_clear", "returned_sound", "ebp_not_stored", "ebx_not_stored",
    "esi_not_stored", "edi_not_stored", "ebp_not_restored", "ebx_not_restored",
    "esi_not_restored", "edi_not_restored", "arg_word_dropped", "esp_ret_plain",
    "esp_ret_cleans_two",
)
GATE_MUTATIONS = (
    "gate_inverted", "gate_from_sibling", "entry_zero_dropped", "entry_zero_one",
    "entry_zero_from_gate", "flag_c_dropped", "flag_c_zero", "flag_c_is_d",
    "flag_c_written_on_miss", "flag_d_dropped", "flag_d_zero", "flag_d_is_c",
    "flag_shared_dropped", "flag_shared_one", "flag_shared_zero", "second_skipped",
    "second_bounds_first", "second_on_miss_only", "x_lower_dropped",
    "y_upper_dropped", "width_sibling", "band_sibling", "x_offsets_swapped",
    "cursor_site_sibling", "cursor_call_dropped", "clear_call_dropped",
    "clear_call_predicted", "clear_site_sibling", "break_call_dropped",
    "break_site_sibling", "break_word_dropped", "record_field_dropped",
    "record_field_zero", "record_field_from_clear", "record_second_dropped",
    "record_second_one", "record_pointer_off", "site_dropped", "returned_zero",
    "returned_incoming", "returned_clear", "returned_gate", "edi_not_stored",
    "esi_not_stored", "ebp_not_stored", "edi_from_answer",
    "ebx_from_answer", "esi_not_restored", "arg_word_dropped", "esp_ret_plain",
    "esp_ret_cleans_two",
)


RESET_MUTATIONS = (
    "flag_c_dropped", "flag_c_zero", "flag_c_is_shared", "flag_shared_dropped",
    "flag_shared_one", "flag_shared_from_c", "flag_a_written",
    "clear_call_dropped", "clear_call_predicted", "break_call_dropped",
    "break_site_sibling", "break_word_dropped", "record_field_dropped",
    "record_field_zero", "record_field_from_clear", "record_second_dropped",
    "record_second_one", "record_pointer_off", "site_dropped", "returned_zero",
    "returned_incoming", "returned_clear", "ebp_not_stored", "ebp_not_restored",
    "esi_not_restored", "edi_not_restored", "ebx_from_answer", "arg_word_dropped",
    "esp_ret_plain", "esp_ret_cleans_two",
)


def plant_hit(case):
    """FUN_004601f0 plants the two rectangle globals from the case."""
    return ((BASE, case[0]), (TOP, case[1]))

def plant_gate(case):
    """FUN_004602e0 plants the two rectangle globals and the gate word."""
    return ((BASE, case[0]), (TOP, case[1]), (FLAG_SHARED, case[2]))


SPECS = (
    Spec(0x4601F0, "frame_click_hit",
         {"sound": 4, "clear": 5, "break": 6}, plant_hit,
         (FLAG_A, FLAG_SHARED, FLAG_B), (BASE, TOP, FLAG_A, FLAG_SHARED, FLAG_B),
         FRAME_HIT_LOW, FRAME_HIT_WORDS, hit_fixtures(), HIT_MUTATIONS, hit_plan),
    Spec(0x4602E0, "frame_click_gate",
         {"clear": 4, "break": 5}, plant_gate,
         (FLAG_A, FLAG_B, FLAG_C, FLAG_D),
         (BASE, TOP, FLAG_A, FLAG_SHARED, FLAG_B, FLAG_C, FLAG_D),
         FRAME_GATE_LOW, FRAME_GATE_WORDS, gate_fixtures(), GATE_MUTATIONS, gate_plan),
    Spec(0x4603E0, "frame_click_reset",
         {"sound": 2, "clear": 0, "break": 1}, plant_hit,
         (FLAG_A, FLAG_SHARED, FLAG_B, FLAG_C, FLAG_D),
         (BASE, TOP, FLAG_A, FLAG_SHARED, FLAG_B, FLAG_C, FLAG_D),
         FRAME_RESET_LOW, FRAME_RESET_WORDS, reset_fixtures(), RESET_MUTATIONS,
         reset_plan),
)
KEYS = ("frame", "record", "x_calls", "y_calls", "sounds", "clears", "breaks",
        "left", "esp", "eax", "ebp", "ebx", "esi", "edi")


def check(spec, rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(spec.fixtures)
    while len(cases) < count:
        cases.append(random_case(rng, spec))
    for number, case in enumerate(cases):
        inputs, answers = case
        got = rig.run(spec, inputs, answers)
        want = spec.plan(inputs, answers, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} {spec.name} "
                        f"inputs={case!r} {key}: got={short(got[key])!r} "
                        f"want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} {spec.name} did not return: "
                    f"eip={got['eip']:08x}")
    return None


def short(value):
    """An image is too long to print: show the dwords that differ from the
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
        ran = max(args.count, len(spec.fixtures))
        print(f"ok: {ran} cases for FUN_{spec.addr:08x} {spec.name}")
        if args.mutation_check:
            for mutation in spec.mutations:
                caught = check(spec, rig, args.seed, args.count, mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught FUN_{spec.addr:08x}.{mutation}: {caught[:140]}")

if __name__ == "__main__":
    main()
