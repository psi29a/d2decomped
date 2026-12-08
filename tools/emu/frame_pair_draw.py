# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045fbc0, FUN_0045fd20 and FUN_00460060 on game.exe 1.14d, against models
written from their disassembly.

Run: cd tools/emu && .venv/bin/python frame_pair_draw.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045fbc0 FUN_0045fd20 FUN_00460060

Three frame-draw helpers of one family. `FUNCS` holds one row per function and
`SHAPES` the constants each reads, so a further helper of the family joins with
one more row. The family's body is: `PUSH EBP; MOV EBP,ESP; SUB ESP,0x48`; a
0x48-byte buffer at `ebp-0x48` that `0x681ef0` (the memset, a plain `RET`, so the
caller cleans its three words with `ADD ESP,0xc`) fills with the byte 0; one
picked global stored at buffer `+0x34`; one word stored at buffer `+0`; buffer
`+0x40` stored 0; then `0x4f6480` (the frame draw) run once or twice with six
stack words that the callee pops, so no `ADD ESP` follows the call; and the tail
`MOV ESP,EBP; POP EBP; RET 4`, or `RET 8` for the helper that takes two words.

`FUN_0045fbc0` (0x45fbc0..0x45fc5b, 155 bytes, 44 instructions), disassembled
2026-12-05:

    PUSH EBP; MOV EBP,ESP; SUB ESP,0x48
    PUSH 0x48; LEA EAX,[EBP-0x48]; PUSH 0; PUSH EAX; CALL 0x681ef0; ADD ESP,0xc
    CMP dword ptr [EBP+8],0; JZ pick_b
    MOV ECX,[0x7a523c]; MOV [EBP-0x14],ECX; JMP drawn
    pick_b:
    MOV EDX,[0x7a5244]; MOV [EBP-0x14],EDX
    drawn:
    MOV ECX,[0x7a2858]; PUSH 0; PUSH 5; PUSH -1; MOV EAX,0x148; SUB EAX,[0x7a285c]
    ADD ECX,0xbc; PUSH EAX; PUSH ECX; LEA EDX,[EBP-0x48]; PUSH EDX
    MOV dword ptr [EBP-8],0; MOV dword ptr [EBP-0x48],0; CALL 0x4f6480
    MOV ECX,[0x7a2858]; PUSH 0; PUSH 5; PUSH -1; MOV EAX,0x148; SUB EAX,[0x7a285c]
    ADD ECX,0x1bc; PUSH EAX; PUSH ECX; LEA EDX,[EBP-0x48]; PUSH EDX
    MOV dword ptr [EBP-0x48],1; CALL 0x4f6480
    MOV ESP,EBP; POP EBP; RET 4

`FUN_0045fd20` (0x45fd20..0x45fd7a, 90 bytes, 29 instructions), disassembled
2026-12-05:

    PUSH EBP; MOV EBP,ESP; SUB ESP,0x48
    PUSH 0x48; LEA EAX,[EBP-0x48]; PUSH 0; PUSH EAX; CALL 0x681ef0
    MOV ECX,[0x7a5240]; MOV EDX,[EBP+8]; ADD ESP,0xc
    PUSH 0; PUSH 5; MOV [EBP-0x14],ECX; MOV ECX,[0x7a2858]; PUSH -1
    MOV EAX,0x13e; SUB EAX,[0x7a285c]; ADD ECX,0x110; PUSH EAX
    MOV [EBP-0x48],EDX; PUSH ECX; LEA EDX,[EBP-0x48]; PUSH EDX
    MOV dword ptr [EBP-8],0; CALL 0x4f6480
    MOV ESP,EBP; POP EBP; RET 4

`FUN_00460060` (0x460060..0x4600e7, 136 bytes, 43 instructions), disassembled
2026-12-05:

    PUSH EBP; MOV EBP,ESP; SUB ESP,0x48
    PUSH 0x48; LEA EAX,[EBP-0x48]; PUSH 0; PUSH EAX; CALL 0x681ef0; ADD ESP,0xc
    MOV ECX,[0x7a5240]; MOV EDX,[EBP+8]; MOV [EBP-0x14],ECX
    MOV ECX,[0x7a2858]; PUSH 0; PUSH 5; PUSH -1; MOV EAX,0x13e; SUB EAX,[0x7a285c]
    ADD ECX,0xce; PUSH EAX; MOV [EBP-0x48],EDX; PUSH ECX; LEA EDX,[EBP-0x48]
    PUSH EDX; MOV dword ptr [EBP-8],0; CALL 0x4f6480
    MOV EDX,[0x7a2858]; MOV EAX,[EBP+0xc]; PUSH 0; PUSH 5; PUSH -1
    MOV ECX,0x13e; SUB ECX,[0x7a285c]; ADD EDX,0x152; PUSH ECX; MOV [EBP-0x48],EAX
    PUSH EDX; LEA EAX,[EBP-0x48]; PUSH EAX; CALL 0x4f6480
    MOV ESP,EBP; POP EBP; RET 8

`FUN_0045fbc0` and `FUN_0045fd20` take the one stack word `first` (arguments on
the stack, cleaned by the function: `ret 4`), read through `[ebp+8]`, and
`FUN_00460060` takes two, `[ebp+8]` then `[ebp+0xc]`, cleaned by `ret 8`. In
`FUN_0045fbc0` a non-zero `first` stores `DAT_007a523c` at buffer `+0x34` and a
zero `first` stores `DAT_007a5244`, buffer `+0` takes 0 before the first draw and
1 before the second, and the draw runs twice with `DAT_007a2858 + 0xbc` then
`+ 0x1bc`. In `FUN_0045fd20` the pick is unconditional - `DAT_007a5240` is stored
at buffer `+0x34` whatever `first` is - buffer `+0` takes `first` itself, and the
draw runs once with `DAT_007a2858 + 0x110`. In `FUN_00460060` the pick is
unconditional too, buffer `+0x34` takes `DAT_007a5240` once, buffer `+0x40` takes
0 once, buffer `+0` takes the first argument before the draw at `DAT_007a2858 +
0xce` and the second argument before the draw at `DAT_007a2858 + 0x152`, and the
three compute their third word as `0x148 - DAT_007a285c`, `0x13e - DAT_007a285c`
resp., an unsigned subtraction, and pass `0xffffffff`, 5 and 0. `ECX` and `EDX`
carry nothing in. `EAX` after the call is the answer of the last draw.

Watched memory is the 0xb0 bytes from `entry ESP - 0x70` to `entry ESP + 0x40`,
the entry ESP being the slot `machine.call` leaves its return address in, that is
`SP_INIT - 4 * (1 + n_args)`; it is planted as a sentinel pattern before the call:
the last draw's return address at `entry ESP - 0x68` and its six words at
`-0x64..-0x50`, the buffer's 18 dwords at `-0x4c..-0x08`, the saved `EBP` at
`-0x04`, the return address at the entry ESP, the one or two argument words above
it and a sentinel elsewhere (so the three words the memset call pushes at
`-0x5c..-0x54` and the stack below the buffer keep the sentinel). Each draw call
is read at the dword its buffer argument points at as well, so the word stored at
buffer `+0` before the first draw is watched although the second draw overwrites
it. The registers kept are `EBP`, restored by `MOV ESP,EBP; POP EBP`, and `ESI`
and `EDI`, which the three functions do not touch; `EAX` is what the last draw's
answer leaves. The ESP the call leaves is `SP_INIT`, where `machine.call` started:
`POP EBP` and `RET 4` (one argument) or `RET 8` (two) undo the frame and the
argument words. The globals are read, not written, and are checked
after the call and before they are restored. `--mutation-check` plants one defect
at a time in the model. `d2d` has no counterpart of either function.
"""
import argparse
import hashlib
import os
import random
import struct
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
MEMSET = 0x681EF0             # memset(buf, byte, count), a plain RET
DRAW = 0x4F6480               # the frame draw: six stack words the callee pops
BASE = 0x7A2858               # DAT_007a2858, added to the x offsets
TOP = 0x7A285C                # DAT_007a285c, subtracted from the two constants
PICK_A = 0x7A523C             # FUN_0045fbc0: the word at buffer +0x34 when first is nonzero
PICK_B = 0x7A5244             # FUN_0045fbc0: the word at buffer +0x34 when first is 0
PICK_C = 0x7A5240             # FUN_0045fd20: the word at buffer +0x34, on both arms
ALL_GLOBALS = (BASE, TOP, PICK_A, PICK_B, PICK_C)
BUFFER_SIZE = 0x48
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ESP_AFTER_RET = SP_INIT        # machine.call's ESP: POP EBP and RET n undo the frame
FRAME_WORDS = 0xB0 // 4        # the window runs from entry ESP - 0x70 to + 0x40


def entry_esp(shape):
    """The slot machine.call leaves the return address in: 4 * (1 + n_args) bytes
    below SP_INIT, the stack words above it being the arguments."""
    return SP_INIT - 4 * (1 + shape.n_args)


def frame_low(shape):
    """The watched window starts 0x70 bytes below the entry ESP."""
    return entry_esp(shape) - 0x70


def buffer_of(shape):
    """ebp - 0x48, ebp being the entry ESP less 4 (the PUSH EBP)."""
    return entry_esp(shape) - 4 - BUFFER_SIZE


# the dword index of each slot of the frame, from frame_low(shape)
I_SITE2 = (0x70 - 0x68) // 4   # the return address of the last draw call
I_ARGS = I_SITE2 + 1           # the last draw's six words, +0x64 down to +0x50
I_BUFFER = (0x70 - 0x4C) // 4
I_SAVED_EBP = I_BUFFER + BUFFER_SIZE // 4
I_RET = I_BUFFER + BUFFER_SIZE // 4 + 1     # the entry ESP itself
SAVED_EBP = 0x44444444        # the incoming EBP, pushed and popped
SAVED_ESI = 0x22222222        # the incoming ESI, not touched
SAVED_EDI = 0x55555555        # the incoming EDI, not touched
IN_EAX = 0x12345678           # the incoming EAX, overwritten by the last draw

Shape = namedtuple("Shape", ("addr", "name", "globals", "pick_pair", "draws",
                             "x_offsets", "decoy_x_offset", "y_const",
                             "decoy_y_const", "memset_site", "decoy_memset_site",
                             "draw_sites", "decoy_draw_sites", "buffer0_const",
                             "fixed", "extra_mutations", "buffer0_arg", "n_args"))

# (first, base, top, the picks of DAT_007a523c, DAT_007a5244)
PAIR_FIXED = (
    (1, 0x100, 0xFFFFFFC4, 0x11111111, 0x22222222),
    (0, 0x100, 0xFFFFFFC4, 0x33333333, 0x44444444),
    (0, 0, 0, 0, 0),
    (1, 0, 0, 0, 0),
    (0x7FFFFFFF, 0x7FFFFFFF, 0x7FFFFFFF, 0x7FFFFFFF, 0x80000000),
    (0x80000000, 0x80000000, 0x80000000, 1, 2),
    (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0),
    (1, 1, 1, 3, 7),
    (0, 0x300, 0xFFFFFFFF, 0x5A5A5A5A, 0x12345678),
    (1, 0x300, 0xFFFFFFFF, 0x12345678, 0x5A5A5A5A),
    (0, 0x200, 5, 0x0F0F0F0F, 0xF0F0F0F0),
    (1, 0x200, 5, 0xF0F0F0F0, 0x0F0F0F0F),
)
# (first, base, top, the word of DAT_007a5240)
SINGLE_FIXED = (
    (0, 0x100, 0xFFFFFFC4, 0x11111111),
    (1, 0x100, 0xFFFFFFC4, 0x22222222),
    (0, 0, 0, 0),
    (1, 0, 0, 0),
    (0x7FFFFFFF, 0x7FFFFFFF, 0x7FFFFFFF, 0x7FFFFFFF),
    (0x80000000, 0x80000000, 0x80000000, 1),
    (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF),
    (1, 1, 1, 3),
    (0, 0x300, 0xFFFFFFFF, 0x5A5A5A5A),
    (1, 0x300, 0xFFFFFFFF, 0x12345678),
    (0, 0x200, 5, 0x0F0F0F0F),
    (1, 0x200, 5, 0xF0F0F0F0),
)
PAIR_SHAPE = Shape(0x45FBC0, "frame_pair_draw", (BASE, TOP, PICK_A, PICK_B), True, 2,
                   (0xBC, 0x1BC), 0x110, 0x148, 0x13E, 0x45FBD3, 0x45FD33,
                   (0x45FC26, 0x45FC55), (0x45FC26, 0x45FC26), True, PAIR_FIXED,
                   ("picked_global_swapped", "x_offsets_swapped", "draw_call_duplicated",
                    "word_is_argument", "returned_first"), None, 1)
# the sites are the addresses the callees are entered with, the instruction after
# each CALL, which the stack keeps
SINGLE_SHAPE = Shape(0x45FD20, "frame_single_draw", (BASE, TOP, PICK_C), False, 1,
                     (0x110,), 0x1BC, 0x13E, 0x148, 0x45FD33, 0x45FBD3,
                     (0x45FD74,), (0x45FC26,), False, SINGLE_FIXED,
                     ("word_one", "draw_call_extra"), (0,), 1)
# (a0, a1, base, top, the word of DAT_007a5240)
TWO_ARG_FIXED = (
    (0, 0, 0x100, 0xFFFFFFC4, 0x11111111),
    (1, 1, 0x100, 0xFFFFFFC4, 0x22222222),
    (0, 1, 0, 0, 0),
    (1, 0, 0, 0, 0),
    (0x7FFFFFFF, 0x80000000, 0x7FFFFFFF, 0x7FFFFFFF, 0x7FFFFFFF),
    (0x80000000, 0x7FFFFFFF, 0x80000000, 0x80000000, 1),
    (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF),
    (1, 2, 1, 1, 3),
    (0, 0x300, 0x300, 0xFFFFFFFF, 0x5A5A5A5A),
    (0x300, 0, 0xFFFFFFFF, 0x300, 0x12345678),
    (0, 0x200, 5, 0x200, 0x0F0F0F0F),
    (0x200, 0, 0x200, 5, 0xF0F0F0F0),
)
TRIPLE_SHAPE = Shape(0x460060, "frame_single_pair_draw", (BASE, TOP, PICK_C), False, 2,
                     (0xCE, 0x152), 0x110, 0x13E, 0x148, 0x460073, 0x45FD33,
                     (0x4600B4, 0x4600E2), (0x4600B4, 0x4600B4), False, TWO_ARG_FIXED,
                     ("word_from_first_argument", "arguments_swapped",
                      "draw_call_duplicated", "returned_first"), (0, 1), 2)
SHAPES = (PAIR_SHAPE, SINGLE_SHAPE, TRIPLE_SHAPE)
FUNCS = tuple((shape.addr, shape.name) for shape in SHAPES)
ENDS = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)


class Rig:
    """One emulator with the globals planted and the frame watched."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.saved_globals = tuple(self.machine.r32(address) for address in ALL_GLOBALS)
        self.memsets = ()
        self.draws = ()
        self.heads = ()
        self.answers = ()
        self.machine.hook(MEMSET, self.on_memset, 0)
        self.machine.hook(DRAW, self.on_draw, 6)

    def on_memset(self, e):
        """0x681ef0: records the return address it is entered with and the three
        words it takes, fills the count bytes with the byte, and returns the buffer."""
        buf, byte, count = e.arg(0), e.arg(1), e.arg(2)
        self.memsets += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)), buf, byte, count),)
        e.mu.mem_write(buf, bytes([byte & 0xFF]) * count)
        return buf

    def on_draw(self, e):
        """0x4f6480: records the return address it is entered with and the six
        words it takes, reads the dword the buffer argument points at, and answers
        one word per call taken from the case."""
        self.draws += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)),)
                       + tuple(e.arg(i) for i in range(6)),)
        self.heads += (e.r32(e.arg(0)),)
        return self.answers[len(self.draws) - 1]

    def run(self, shape, case, answers):
        """Plant the globals and the sentinel frame, call the traced function once
        and return what it wrote and left behind."""
        machine = self.machine
        for address, value in zip(shape.globals, case[shape.n_args:], strict=True):
            machine.w32(address, value)
        machine.mu.mem_write(frame_low(shape), struct.pack("<%dI" % FRAME_WORDS,
                                                           *([SENTINEL] * FRAME_WORDS)))
        self.memsets = ()
        self.draws = ()
        self.heads = ()
        self.answers = answers
        machine.call(shape.addr, *case[:shape.n_args], ecx=0x99999999, edx=0x88888888,
                     regs=dict(ebp=SAVED_EBP, esi=SAVED_ESI, edi=SAVED_EDI, eax=IN_EAX),
                     limit=CALL_LIMIT)
        left = tuple(machine.r32(address) for address in shape.globals)
        for address, value in zip(ALL_GLOBALS, self.saved_globals, strict=True):
            machine.w32(address, value)
        return {
            "frame": machine.read(frame_low(shape), FRAME_WORDS * 4),
            "memsets": self.memsets,
            "draws": self.draws,
            "heads": self.heads,
            "left": left,
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
        }


def fixed_cases(shape):
    """The cases of the shape's table with one answer per draw: `first` takes each
    arm with 0 and 1 and reaches the ends of the dword, and the globals run over
    0, 1 and the ends of the dword."""
    return [(case, tuple(0xA0000 + draw for draw in range(shape.draws)))
            for case in shape.fixed]


def random_case(rng, shape):
    """The stack word of FUN_0045fbc0 is 0 half of the time, so both arms of its
    CMP are reached, and the other shapes take a word over the ends of the dword
    most of the time; the globals do the same, so the x words, the y word and the
    word at buffer +0x34 each take their ends."""
    args = []
    for _ in range(shape.n_args):
        if shape.pick_pair:
            arg = 0 if rng.getrandbits(1) == 0 else rng.choice(ENDS[1:])
            if rng.getrandbits(4) == 0:
                arg = rng.getrandbits(32)
        else:
            arg = rng.choice(ENDS) if rng.getrandbits(2) else rng.getrandbits(32)
        args.append(arg)
    words = tuple(rng.choice(ENDS) if rng.getrandbits(2) else rng.getrandbits(32)
                  for _ in range(len(shape.globals)))
    answers = tuple(rng.getrandbits(32) for _ in range(shape.draws))
    return (tuple(args) + words, answers)


def image_word(buffer, index):
    """The dword the frame holds at index `index` while one draw's buffer image is
    in place: the buffer's own dwords, the saved EBP just past them, and the
    sentinel pattern around them."""
    if index == I_SAVED_EBP:
        return SAVED_EBP
    if I_BUFFER <= index < I_BUFFER + len(buffer):
        return buffer[index - I_BUFFER]
    return SENTINEL


def plan(shape, case, answers, mutation=None):
    """What the function should do and leave behind, from the disassembly and the
    case's inputs alone, before any call runs."""
    first = case[0]
    base = case[shape.n_args]
    top = case[shape.n_args + 1]
    # the word stored at buffer +0x34
    if shape.pick_pair:
        picked = case[shape.n_args + 2] if first != 0 else case[shape.n_args + 3]
        if mutation == "picked_global_swapped":
            picked = case[shape.n_args + 3] if first != 0 else case[shape.n_args + 2]
    else:
        picked = case[shape.n_args + 2]
    if mutation == "picked_global_zero":
        picked = 0                                        # bug: the word dropped
    elif mutation == "picked_from_argument":
        picked = first                                    # bug: the stack word read
    # the word stored at buffer +0 before each draw
    if shape.buffer0_const:
        heads_word = list(range(shape.draws))             # the pair's 0 then 1
        if mutation == "word_zeroed":
            heads_word = [0] * shape.draws                # bug: the setup stores 0
        elif mutation == "word_is_argument":
            heads_word = [first] * shape.draws            # bug: the argument stored
    else:
        heads_word = [case[index] for index in shape.buffer0_arg]
        if mutation == "word_zeroed":
            heads_word = [0] * shape.draws                # bug: the store dropped
        elif mutation == "word_one":
            heads_word = [1] * shape.draws                # bug: the sibling's constant
        elif mutation == "word_from_first_argument":
            heads_word = [heads_word[0]] * shape.draws    # bug: a0 both times
        elif mutation == "arguments_swapped":
            heads_word = list(reversed(heads_word))       # bug: the words swapped
    prepared = [0] * (BUFFER_SIZE // 4)
    if mutation == "memset_dropped":
        prepared = [SENTINEL] * len(prepared)             # bug: the fill not applied
    elif mutation == "memset_size_sibling":
        prepared = [SENTINEL] + prepared[1:]              # bug: 0x44 bytes filled
    elif mutation == "memset_fill_one":
        prepared = [0xFF] * len(prepared)                 # bug: another fill byte
    prepared[0x34 // 4] = SENTINEL if mutation == "picked_store_dropped" else picked
    prepared[0x40 // 4] = SENTINEL if mutation == "frame_word_dropped" else 0
    buffers = [list(prepared) for _ in range(shape.draws)]
    for draw, word in enumerate(heads_word):
        buffers[draw][0] = word
    y = (shape.y_const - top) & M32
    if mutation == "y_sign_dropped":
        y = (shape.y_const + top) & M32                   # bug: the SUB read as an ADD
    elif mutation == "y_from_base":
        y = (shape.y_const - base) & M32                  # bug: the wrong global
    elif mutation == "y_constant":
        y = shape.y_const                                 # bug: the global not read
    elif mutation == "y_constant_sibling":
        y = (shape.decoy_y_const - top) & M32             # bug: the sibling's constant
    xs = tuple((base + off) & M32 for off in shape.x_offsets)
    if mutation == "x_no_offset":
        xs = (base,) * len(xs)                            # bug: the ADD dropped
    elif mutation == "x_offset_sibling":
        xs = ((case[1] + shape.decoy_x_offset) & M32,) * len(xs)   # bug: the sibling
    elif mutation == "x_offsets_swapped":
        xs = (xs[1], xs[0])                               # bug: the two draws swapped
    alpha, kind, palette = 0xFFFFFFFF, 5, 0
    if mutation == "alpha_zero":
        alpha = 0                                         # bug: -1 read as 0
    elif mutation == "kind_four":
        kind = 4                                          # bug: the sibling's draw type
    elif mutation == "palette_one":
        palette = 1                                       # bug: the palette word
    buffer_arg = buffer_of(shape)
    if mutation == "buffer_pointer_off":
        buffer_arg = buffer_of(shape) + 4                 # bug: the wrong buffer offset
    sites = shape.draw_sites
    if mutation == "draw_site_sibling":
        sites = shape.decoy_draw_sites                    # bug: another call's site
    if mutation == "site_dropped":
        sites = sites[:-1] + (SENTINEL,)                  # bug: the site not stored
    if mutation == "calls_empty":
        memsets, draws = (), ()                           # bug: no call predicted
    else:
        if mutation == "memset_dropped":
            memsets = ()                                  # bug: the memset not called
        elif mutation == "memset_size_sibling":
            memsets = ((shape.memset_site, buffer_of(shape), 0, 0x44),)
        elif mutation == "memset_site_sibling":
            memsets = ((shape.decoy_memset_site, buffer_of(shape), 0, BUFFER_SIZE),)
        else:
            memsets = ((shape.memset_site, buffer_of(shape), 0, BUFFER_SIZE),)
        draws = tuple((sites[call], buffer_arg, xs[call], y, alpha, kind, palette)
                      for call in range(shape.draws))
        if mutation == "draw_call_duplicated":
            draws = (draws[0], draws[0])                  # bug: the first call twice
        elif mutation == "draw_call_extra":
            draws = draws + (draws[0],)                   # bug: a call that is not made
    eax = answers[shape.draws - 1]
    if mutation == "returned_first":
        eax = answers[0]                                  # bug: the first draw's answer
    elif mutation == "returned_zero":
        eax = 0                                           # bug: EAX cleared
    elif mutation == "returned_incoming":
        eax = IN_EAX                                      # bug: EAX left alone
    esp = ESP_AFTER_RET
    if mutation == "esp_ret_plain":
        esp = ESP_AFTER_RET - 4                           # bug: the ret 4 read as a RET
    elif mutation == "esp_ret_cleans_two":
        esp = ESP_AFTER_RET + 4                           # bug: the argument read as two
    elif mutation == "esp_no_mov_esp":
        esp = ESP_AFTER_RET - BUFFER_SIZE                 # bug: MOV ESP,EBP dropped
    words = [SENTINEL] * FRAME_WORDS
    words[I_SITE2] = sites[-1]
    # each draw pushes at the same six slots, so the last call's words are there
    for index, value in enumerate((buffer_arg, xs[-1], y, alpha, kind, palette)):
        words[I_ARGS + index] = value
    for index, value in enumerate(buffers[-1]):
        words[I_BUFFER + index] = value
    words[I_SAVED_EBP] = SENTINEL if mutation == "ebp_not_pushed" else SAVED_EBP
    words[I_RET] = emu.RET_MAGIC
    for argument in range(shape.n_args):
        words[I_RET + 1 + argument] = (SENTINEL if mutation == "arg_word_dropped"
                                       and argument == 0 else case[argument])
    head_index = (buffer_arg - frame_low(shape)) // 4
    heads = tuple(image_word(buffers[draw], head_index) for draw in range(shape.draws))
    return {
        "frame": struct.pack("<%dI" % FRAME_WORDS, *words),
        "memsets": memsets,
        "draws": draws,
        "heads": heads,
        "left": tuple(case[shape.n_args:]),               # the globals are read, not written
        "esp": esp,
        "eax": eax,
        "ebp": 0 if mutation == "ebp_not_restored" else SAVED_EBP,
        "esi": SAVED_ESI,
        "edi": SAVED_EDI,
    }


SHARED_MUTATIONS = (
    "memset_dropped", "memset_size_sibling", "memset_fill_one", "picked_store_dropped",
    "picked_global_zero", "picked_from_argument", "frame_word_dropped", "word_zeroed",
    "y_sign_dropped", "y_from_base", "y_constant", "y_constant_sibling", "x_no_offset",
    "x_offset_sibling", "alpha_zero", "kind_four", "palette_one", "buffer_pointer_off",
    "draw_site_sibling", "site_dropped", "memset_site_sibling", "calls_empty",
    "returned_zero", "returned_incoming", "ebp_not_restored", "ebp_not_pushed",
    "arg_word_dropped", "esp_ret_plain", "esp_ret_cleans_two", "esp_no_mov_esp",
)
KEYS = ("frame", "memsets", "draws", "heads", "left", "esp", "eax", "ebp", "esi", "edi")


def mutations_of(shape):
    """The defects this shape's model can carry: the shared ones plus its own."""
    return SHARED_MUTATIONS + shape.extra_mutations


def check(shape, rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(shape)
    while len(cases) < count:
        cases.append(random_case(rng, shape))
    for number, case in enumerate(cases):
        inputs, answers = case
        got = rig.run(shape, inputs, answers)
        want = plan(shape, inputs, answers, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{shape.addr:08x} {shape.name} "
                        f"inputs={case!r} {key}: got={short(got[key])!r} "
                        f"want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{shape.addr:08x} {shape.name} did not return: "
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
    for shape in SHAPES:
        difference = check(shape, rig, args.seed, args.count)
        if difference:
            raise SystemExit(f"FAIL {difference}")
        print(f"ok: {args.count} cases for FUN_{shape.addr:08x} {shape.name}")
        if args.mutation_check:
            for mutation in mutations_of(shape):
                caught = check(shape, rig, args.seed, args.count, mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} not caught "
                                     f"for FUN_{shape.addr:08x}")
                print(f"caught FUN_{shape.addr:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()