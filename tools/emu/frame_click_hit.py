# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004601f0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python frame_click_hit.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004601f0

The click test of the client's frame panel. `FUN_004601f0` (0x4601f0..0x4602d2,
227 bytes, 72 instructions), disassembled 2026-12-05:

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

One stack word `record` (argument on the stack, cleaned by the function, `ret 4`),
read through `[ebp+8]`; `ECX` and `EDX` carry nothing in. The two rectangles are
`DAT_007a2858 + 0xce` and `DAT_007a2858 + 0x152` on the left, `0x60` wide with
both bounds reached, and `0x136 - DAT_007a285c` less `0x20` to
`0x136 - DAT_007a285c` on the top; the four tests are signed (`JL` and `JG`), and
the first rectangle is tried first. A hit stores 1 at `DAT_007a524c` (first) or
`DAT_007a5250` (second), then 1 at `DAT_007a5248`, calls `0x4b9a00` (the sound
start) with `ECX` 4, `EDX` 0 and three stack words 0 that it pops, and stores 1 at
`record + 0x18` and 0 at `record + 0x1c` before `0x420290`, which pops the one
word pushed. A miss of both calls `0x44da70` (the clear clicks, a plain `RET`)
instead and stores the constant 1 at `record + 0x18`. EAX after the call is the
answer of `0x420290`; `EBP`, `EBX`, `ESI` and `EDI` come back from the four `POP`s
and the call leaves the entry ESP + 8.

Watched memory is the 0x80 bytes from `entry ESP - 0x40` to `entry ESP + 0x40`,
planted as a sentinel pattern: on a hit path the sound call's return address at
`entry ESP - 0x20`, the three words it is entered with at `-0x1c..-0x14`, the
`0x420290` return address at `-0x18`, the record word at `-0x14`, the four saved
registers at `-0x10..-0x04`, the return address at the entry ESP and the argument
word above it, and on a miss path only the `-0x18` site, the record word, the
saved registers and the two words at and above the entry ESP (so `-0x20` and
`-0x1c` keep the sentinel). The 0x40 bytes of the record at `SP_INIT - 0x1000`,
planted the same way with 0x10 sentinel bytes on each side, are watched too: a hit
writes `+0x18` and `+0x1c`, a miss the same two. The globals `DAT_007a524c`,
`DAT_007a5248` and `DAT_007a5250` are planted with the sentinel and read after
the call and before they are restored, and `DAT_007a2858` and `DAT_007a285c` are
read, not written. The registers kept are `EBP`, `EBX`, `ESI` and `EDI`, all four
pushed and popped, and `EAX`. The five callees are hooked: `0x468730` and
`0x468740` with 0 stack words, `0x4b9a00` with the 3 it pops, `0x44da70` with 0
and `0x420290` with the 1 it pops; each answers one word of the case.
`--mutation-check` plants one defect at a time in the model. `d2d` has no
counterpart of this function.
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
FLAG_A = 0x7A524C            # 1 when the first rectangle is hit
FLAG_SHARED = 0x7A5248       # 1 on either hit
FLAG_B = 0x7A5250            # 1 when the second rectangle is hit
ALL_GLOBALS = (BASE, TOP, FLAG_A, FLAG_SHARED, FLAG_B)
FLAGS = (FLAG_A, FLAG_SHARED, FLAG_B)
X_OFFSETS = (0xCE, 0x152)    # the two rectangles' left edges
WIDTH = 0x60                 # their width, the upper bound included
COLOUR = 0x136               # 0x136 - DAT_007a285c is their bottom edge
BAND = 0x20                  # and their top is that less 0x20
SOUND_ID = 4
RECORD_FIELD = 0x18          # the record's flag word, 1 on both paths
RECORD_SECOND = 0x1C         # the record's second word, 0 on both paths
SITE_SOUND = 0x460250        # the return address of the sound call
SITE_BREAK_HIT = 0x460263    # the return address of 0x420290 on the hit path
SITE_BREAK_MISS = 0x4602CC   # the same on the miss path
SITE_CLEAR = 0x4602B5        # the return address of the clear clicks
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8      # emu.call pushes RET_MAGIC and the one stack word
ESP_AFTER_RET = ENTRY_ESP + 8
FRAME_LOW = ENTRY_ESP - 0x40
FRAME_WORDS = 0x80 // 4
RECORD = SP_INIT - 0x1000    # the click record, out of the frame's way
RECORD_WORDS = 0x40 // 4
RECORD_BLOCK = RECORD - 0x10
RECORD_BLOCK_WORDS = RECORD_WORDS + 8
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


def hit_fixtures():
    """Cases on both sides of each of the four tests, inclusive, over pairs of
    globals that reach the ends of the dword and wrap the rectangle's right edge.
    The four cursor words are the answers the two getters give."""
    cases = []
    for base, top in ((0x100, 0), (0, 0), (1, 1), (0x7FFFFFFF, 0x80000000),
                      (0x80000000, 0x136), (0xFFFFFFFF, 0xFFFFFFFF), (0x300, 0x137),
                      (0xFFFFFEA0, 0x136), (0xFFFFFE4E, 0)):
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
        cases += tuple(((base, top), cursor + (0x0C0C0004, 0x0C0C0005, 0x0C0C0006))
                       for cursor in rows)
    return tuple(cases)


def random_case(rng):
    """The cursor lands inside a rectangle most of the time and outside the rest,
    so both the hit and the miss path are reached, and the two globals run over
    the ends of the dword now and then."""
    base = rng.choice(ENDS) if rng.getrandbits(3) == 0 else rng.getrandbits(32)
    top = rng.choice(ENDS) if rng.getrandbits(3) == 0 else rng.getrandbits(32)
    bottom, _ = band(top)
    (left, other), _ = rectangles(base)

    def cursor(centre):
        if rng.getrandbits(4) < 12:
            return (centre + rng.randint(0, WIDTH)) & M32     # inside, bound included
        if rng.getrandbits(2) == 0:
            return rng.choice(ENDS)
        return (centre + rng.choice((-1, 1, WIDTH + 1, 0x80))) & M32

    answers = tuple(rng.getrandbits(32) for _ in range(7))
    answers = ((cursor(left), cursor(bottom), cursor(other), cursor(bottom))
               + answers[4:])
    return (base, top), answers


class Rig:
    """One emulator with the globals, the frame and the record planted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.saved_globals = tuple(self.machine.r32(address) for address in ALL_GLOBALS)
        self.x_calls = ()
        self.y_calls = ()
        self.sounds = ()
        self.clears = ()
        self.breaks = ()
        self.answers = ()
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
        return self.answers[4]

    def on_clear(self, e):
        """0x44da70: records the return address it is entered with and answers the
        clear-clicks slot."""
        self.clears += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)),),)
        return self.answers[5]

    def on_break(self, e):
        """0x420290: records the return address it is entered with and the word it
        takes, and answers the record slot."""
        self.breaks += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)), e.arg(0)),)
        return self.answers[6]

    def run(self, case, answers):
        """Plant the globals, the sentinel frame and the sentinel record, call the
        traced function once and return what it wrote and left behind."""
        machine = self.machine
        for address, value in zip((BASE, TOP), case):
            machine.w32(address, value)
        for address in FLAGS:
            machine.w32(address, SENTINEL)
        machine.mu.mem_write(FRAME_LOW, struct.pack("<%dI" % FRAME_WORDS,
                                                    *([SENTINEL] * FRAME_WORDS)))
        machine.mu.mem_write(RECORD_BLOCK,
                             struct.pack("<%dI" % RECORD_BLOCK_WORDS,
                                         *([SENTINEL] * RECORD_BLOCK_WORDS)))
        self.x_calls = ()
        self.y_calls = ()
        self.sounds = ()
        self.clears = ()
        self.breaks = ()
        self.answers = answers
        machine.call(0x4601F0, RECORD, ecx=0x99999999, edx=0x88888888,
                     regs=dict(ebp=SAVED_EBP, ebx=SAVED_EBX, esi=SAVED_ESI,
                               edi=SAVED_EDI, eax=IN_EAX),
                     limit=CALL_LIMIT)
        left = tuple(machine.r32(address) for address in ALL_GLOBALS)
        for address, value in zip(ALL_GLOBALS, self.saved_globals):
            machine.w32(address, value)
        return {
            "frame": machine.read(FRAME_LOW, FRAME_WORDS * 4),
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


def plan(case, answers, mutation=None):
    """What the function should do and leave behind, from the disassembly and the
    case's inputs alone, before any call runs."""
    base, top = case
    x1, y1, x2, y2 = answers[0], answers[1], answers[2], answers[3]
    (left, other), (right, right_b) = rectangles(base, mutation)
    bottom, upper = band(top, base, mutation)

    def inside(x, y, edge, far, low, high):
        """The four signed tests of one rectangle."""
        first = signed(x) >= signed(edge)
        second = signed(x) <= signed(far)
        third = signed(y) >= signed(low)
        fourth = signed(y) <= signed(high)
        if mutation == "x_lower_dropped":
            first = True                                    # bug: the JL not taken
        elif mutation == "x_upper_dropped":
            second = True                                   # bug: the JG not taken
        elif mutation == "y_lower_dropped":
            third = True                                    # bug: the JL not taken
        elif mutation == "y_upper_dropped":
            fourth = True                                   # bug: the JG not taken
        elif mutation == "x_test_inverted":
            first, second = not second, not first           # bug: the two read swapped
        return first and second and third and fourth
    hit_a = inside(x1, y1, left, right, upper, bottom)
    hit_b = inside(x2, y2, other, right_b, upper, bottom)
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
    x_sites = (0x460212,) + ((0x460286,) if not hit_a else ())
    y_sites = (0x460219,) + ((0x46028D,) if not hit_a else ())
    if mutation == "cursor_site_sibling":
        y_sites = (0x460219,) * len(y_sites)                # bug: another call's site
    x_calls = tuple((site, answers[2 * index]) for index, site in enumerate(x_sites))
    y_calls = tuple((site, answers[2 * index + 1]) for index, site in enumerate(y_sites))
    sounds, clears = (), ()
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
        clears = ((SITE_CLEAR,),)
        if mutation == "clear_call_dropped":
            clears = ()                                     # bug: no clear predicted
    if mutation == "clear_call_predicted":
        clears = ((SITE_CLEAR,),)                           # bug: a call that is not made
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
    if mutation == "record_field_dropped":
        pass                                                # bug: the store dropped
    elif mutation == "record_field_zero":
        value = 0                                           # bug: 0 stored
    elif mutation == "record_field_from_sound":
        value = answers[4]                                  # bug: another call's word
    else:
        store(RECORD_FIELD, value)
    if mutation == "record_second_dropped":
        pass                                                # bug: the store dropped
    elif mutation == "record_second_one":
        store(RECORD_SECOND, 1)                             # bug: 1 stored
    else:
        store(RECORD_SECOND, 0)
    frame_words = [SENTINEL] * FRAME_WORDS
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
        eax = answers[4]                                    # bug: another callee's word
    esp = ESP_AFTER_RET
    if mutation == "esp_ret_plain":
        esp = ESP_AFTER_RET - 4                             # bug: the ret 4 read as a RET
    elif mutation == "esp_ret_cleans_two":
        esp = ESP_AFTER_RET + 4                             # bug: two words cleaned
    return {
        "frame": struct.pack("<%dI" % FRAME_WORDS, *frame_words),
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


MUTATIONS = (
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
KEYS = ("frame", "record", "x_calls", "y_calls", "sounds", "clears", "breaks",
        "left", "esp", "eax", "ebp", "ebx", "esi", "edi")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(hit_fixtures())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        inputs, answers = case
        got = rig.run(inputs, answers)
        want = plan(inputs, answers, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_004601f0 frame_click_hit "
                        f"inputs={case!r} {key}: got={short(got[key])!r} "
                        f"want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_004601f0 frame_click_hit did not return: "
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
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for FUN_004601f0 frame_click_hit")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_004601f0.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()