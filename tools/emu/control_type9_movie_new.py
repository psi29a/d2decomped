# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_00506b70 of game.exe 1.14d, the kind-9 movie control constructor,
against a model transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python control_type9_movie_new.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00506b70

`FUN_00506b70` (193 bytes, 0x506b70..0x506c30, `RET 0xc`) takes the three
stack words the kind-9 row of the character-create control table pushes and
the pair in ECX/EDX, and builds the 0x150-byte kind-9 control. The kind-9
row of `FUN_004f93c0` (the per-kind dispatch char-create-table.md:180
describes, reached from register_record at :177) pushes the record's +0x20,
+0x10 and +0xc words and passes +4 in ECX and +8 in EDX; the one call site
is at 0x4f9544 (XrefsTo, 2026-12-17):

    00506b70  PUSH EBP / MOV EBP,ESP / PUSH EBX / PUSH ESI / PUSH EDI
    00506b76  PUSH 0x0                       ; the alloc flag word
    00506b78  MOV EDI,EDX / MOV EBX,ECX      ; the pair kept
    00506b7c  PUSH 0x23                      ; the alloc line word
    00506b7e  MOV EDX,0x6dd00c               ; ".\Src\D2WinSmack.cpp"
    00506b83  MOV ECX,0x150
    00506b88  CALL 0x0040b380                ; the debug allocator
    00506b8d  PUSH 0x150 / PUSH 0x0 / PUSH ESI
    00506b97  CALL 0x00681ef0                ; the real memset, zeroes the block
    00506b9c  MOV EDX,[EBP+8] / MOV ECX,[EBP+0xc]
    00506ba2  MOV dword ptr [ESI],0x9        ; the kind tag
    00506ba8  MOV EAX,[0x006ce268] / OR dword ptr [ESI+0x8],EAX
    00506bb0  MOV EAX,[ESI+0x8] / OR EAX,[0x006ce270]
    00506bb9  MOV [ESI+0x14],EDX             ; arg0
    00506bbc  MOV [ESI+0x8],EAX              ; the two flag dwords ORed
    00506bbf..00506bd0  the zeros at +0x28..+0x3c, arg2 at +0x34
    00506bd5  MOV [ESI+0xc],EBX / MOV [ESI+0x10],EDI   ; the pair
    00506bde  MOV [ESI+0x1c],0x506a90        ; control_type9_video_frame
    00506be5  MOV [ESI+0x24],0x506b10        ; control_type9_run_callback
    00506bec  MOV byte ptr [ESI+0x40],0x0
    00506bf0  MOV [ESI+0x140],EAX / MOV [ESI+0x144],EAX
    00506bfc  LEA EAX,[EDX-0x1D4] / CDQ / SUB EAX,EDX / SAR EAX,1
    00506c07  ADD EAX,EBX / MOV [ESI+0x148],EAX
    00506c0f  LEA EAX,[ECX-0x3C] / CDQ / SUB EAX,EDX / SAR EAX,1
    00506c17  ADD ESP,0xc / ADD EAX,EDI
    00506c1c  PUSH ESI / MOV [ESI+0x14c],EAX
    00506c23  CALL 0x004f9210                ; the control-list append
    00506c28  POP EDI / MOV EAX,ESI / POP ESI / POP EBX / POP EBP / RET 0xc

What the block carries: the kind 9 at +0 (the row char-create-table.md:192
left "(unknown)"); the flag word +8 = the dwords at 0x6ce268 and 0x6ce270
ORed (the two leading entries of the 1 << i bit table, the words 1 and 4 in
the shipped image as the control_type9_run_callback oracle asserts; the rig
here drives both per case); the pair at +0xc/+0x10, the fields
control_type9_pair_store writes (names.tsv); arg0 at +0x14 and arg1 at
+0x18; the handler pointers 0x506a90 (control_type9_video_frame, names.tsv)
and 0x506b10 (control_type9_run_callback, names.tsv) at +0x1c/+0x24; arg2 at
+0x34, the callback slot control_type9_run_callback reads; the zeros at
+0x28..+0x3c and +0x140/+0x144; and the two centering words +0x148 =
ECX + trunc((arg0 - 0x1D4)/2) and +0x14c = EDX + trunc((arg1 - 0x3C)/2), the
CDQ/SUB/SAR halving signed division truncated toward zero after dword wrapping. Then the block goes on the
control list through `FUN_004f9210` (char-create-table.md:214) and comes back
in EAX. The kind-10 constructor `FUN_00507e50` (d2win_progressbar_new.py)
has the same shape with its own tag, line and handler.

The oracle hooks the debug allocator (`FUN_0040b380`, the size/file/line/flag
argument pattern collision.md:4300 describes: here 0x150 bytes, the tag
`.\\Src\\D2WinSmack.cpp` at 0x6dd00c, line 0x23, flag 0) and the append
(`FUN_004f9210`, one stack word). The memset (`FUN_00681ef0`, names in
cel-descriptor-draw.md:29) runs as game.exe code on a dirty block, so a
missed zeroing shows up. The registers the RET keeps: EAX the block, ECX
arg1, EDX the sign of arg1 - 0x3C (the last CDQ), EBX/ESI/EDI/EBP restored,
ESP the entry ESP + 0x10. `--mutation-check` plants one defect at a time in
the model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x506B70
NAME = "control_type9_movie_new"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_HEAD_AT = FUNC                    # 0x506b70
STOCK_HEAD = bytes.fromhex("558bec5356576a00")    # frame, the saves, PUSH 0
STOCK_TAIL_AT = FUNC + 0xB8             # 0x506c28
STOCK_TAIL = bytes.fromhex("5f8bc65e5b5dc20c00")  # the pops and RET 0xc
ALLOC_CALL_AT = FUNC + 0x18             # 0x506b88
ALLOC_CALL = bytes.fromhex("e8f347f0ff")          # CALL 0x40b380
MEMSET_CALL_AT = FUNC + 0x27            # 0x506b97
MEMSET_CALL = bytes.fromhex("e854b31700")         # CALL 0x681ef0
APPEND_CALL_AT = FUNC + 0xB3            # 0x506c23
APPEND_CALL = bytes.fromhex("e8e825ffff")         # CALL 0x4f9210
ALLOC = 0x40B380                        # debug allocator: ECX size, EDX tag,
                                        # the line and the flag pushed
TAG_ADDR = 0x6DD00C                     # the tag the allocator is handed
TAG = b".\\Src\\D2WinSmack.cpp"
LINE = 0x23                            # the alloc line word, pushed last
MEMSET = 0x681EF0                      # the real memset, run as game.exe code
APPEND = 0x4F9210                      # the control-list append, one word
KIND = 9                               # the kind word at +0
BLOCK_SIZE = 0x150                     # the size the allocator is asked for
FLAG_ONE = 0x6CE268                    # DAT_006ce268, driven per case
FLAG_TWO = 0x6CE270                    # DAT_006ce270, driven per case
HANDLER_VIDEO = 0x506A90               # control_type9_video_frame, at +0x1c
HANDLER_RUN = 0x506B10                 # control_type9_run_callback, at +0x24
X_BASE = 0x1D4                         # LEA EAX,[EDX-0x1D4], the +0x148 half
Y_BASE = 0x3C                          # LEA EAX,[ECX-0x3C], the +0x14c half
ALLOC_RET = FUNC + 0x1D                # 0x506b8d, the word the alloc CALL leaves
MEMSET_RET = FUNC + 0x2C               # 0x506b9c, the word it leaves
APPEND_RET = FUNC + 0xB8               # 0x506c28, the word the append CALL leaves
BLOCK = 0x24100000                     # the fake block the allocator hands out
EDGE = 0x10                            # the bytes past the block, untouched
MASK = 0xFFFFFFFF
CALL_LIMIT = 2_000_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 0x10             # the return word and the three arguments
ESP_AFTER_RET = ENTRY_ESP + 0x10       # RET 0xc pops the return word and the three
WINDOW = 0x30                          # the frame below the entry ESP
ABOVE = 0x10                           # the return word and the three arguments
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
OBSERVABLES = ("calls", "below", "above", "block", "esp") + REGISTERS

MUTATIONS = ("alloc_call_skipped", "alloc_size_wrong", "alloc_tag_wrong",
             "alloc_line_wrong", "alloc_flag_one",
             "memset_zero_skipped", "memset_dst_word_lost",
             "memset_ret_word_lost",
             "tag_store_skipped", "tag_value_is_8",
             "flags_or_skipped", "flags_first_only", "flags_second_only",
             "pair_ecx_store_skipped", "pair_swap",
             "arg0_store_skipped", "arg1_store_skipped",
             "arg2_store_skipped", "arg2_offset_is_30",
             "handler_video_wrong", "handler_run_wrong",
             "zero28_is_ff", "word140_is_ff",
             "ceil1_is_floor", "ceil1_offset_is_1d3", "ceil1_adds_edx",
             "ceil1_sar_is_shr", "ceil2_is_floor", "ceil2_offset_is_3b",
             "ceil2_adds_ecx", "ceil2_cdq_zeroed",
             "append_call_skipped", "append_arg_wrong",
             "append_ret_word_lost", "append_arg_word_lost",
             "esp_off_by_four", "eax_residual_zeroed", "ecx_residual_zeroed",
             "edx_residual_zero", "edx_residual_is_arg1",
             "saved_ebx_word_lost", "saved_ebp_word_lost",
             "block_written_past", "below_edge_written", "above_ret_word_lost")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def signed32(value):
    """The signed reading of a dword."""
    return value - 0x100000000 if value >= 0x80000000 else value


def sign32(value):
    """What CDQ leaves in EDX for a dword: 0 or 0xFFFFFFFF."""
    return 0xFFFFFFFF if signed32(value) < 0 else 0


def ceil_half(delta):
    """The EAX the LEA/CDQ/SUB/SAR sequence leaves: the signed delta halved,
    a negative delta rounding up (the CDQ adds the sign before the shift)."""
    sd = signed32(delta)
    return ((sd + 1) >> 1) if sd < 0 else (sd >> 1)


def incoming_of(seed):
    """The registers the entry sees besides the pair: junk in EAX, EBX, ESI,
    EDI and EBP (EBX, ESI, EDI and EBP come back as they went in)."""
    low = seed & 0xFFFF
    return {"eax": 0x60000000 + low, "ebx": 0x0C000000 + low,
            "esi": 0x40000000 + low, "edi": 0x10000000 + low,
            "ebp": 0x7FFE0000 + low}


def build(seed, arg0, arg1, arg2, ecx, edx, flag_one, flag_two):
    """One case: the three stack words, the pair, the two flag dwords the rig
    writes at 0x6ce268 and 0x6ce270 before the call."""
    return {"seed": seed, "incoming": incoming_of(seed),
            "arg0": arg0, "arg1": arg1, "arg2": arg2,
            "ecx": ecx, "edx": edx,
            "flag_one": flag_one, "flag_two": flag_two}


SHAPES = (
    # (arg0, arg1, arg2, ecx, edx, flag_one, flag_two)
    # 1: the shipped flag values, typical coordinates
    (0x2A0, 0x64, 0x1234, 0x100, 0x200, 1, 4),
    # 2: both deltas negative and odd, the residual EDX is -1
    (0x1D3, 0x3B, 0, 5, 7, 5, 2),
    # 3: the boundary deltas 0, the residual EDX is 0
    (0x1D4, 0x3C, 0xFFFFFFFF, 0, 0, 0x80000000, 1),
    # 4: the large values on both sides
    (0x7FFFFFFF, 0x7FFFFFFF, 0x80000000, 0x7F7F7F7F, 0x01010101,
     0x7F7F7F7F, 0x80000000),
    # 5: the deltas wrap, the pair wide apart
    (1, 1, 0, 0xFFFFFFFF, 1, 0xFFFFFFFF, 0),
    # 6: the inputs zero
    (0, 0, 0, 0, 0, 0, 0),
    # 7: the pair equal
    (0x300, 0x50, 0xABCD, 0x42, 0x42, 3, 0xC),
    # 8: the y delta negative and even
    (0x400, 0x3A, 1, 0x11, 0x22, 0xF0F0F0F0, 0x0F0F0F0F),
    # 9: the high bit set on arg0 and arg1
    (0x80000000, 0xFFFFFFFF, 0x55AA55AA, 0x80000000, 0x7FFFFFFF,
     0xAAAAAAAA, 0x55555555),
    # 10: both deltas negative and even
    (0x100, 0x20, 0x77, 0x99, 0x88, 0x12345678, 0x87654321),
    # 11: the flags disjoint halves
    (0x5A5, 0x1E, 0x9E, 0x6B, 0x3D, 0x00FF0000, 0x0000FFFF),
    # 12: the small positive odd deltas
    (0x1D7, 0x3E, 0x12345678, 0xDEADBEEF, 0xCAFEBABE, 0x5A5A5A5A, 0xA5A5A5A5),
    # 13: arg0 wraps below the base, arg1 tiny
    (0xFFFFFFFF, 2, 0, 1, 0xFFFFFFFF, 0x80000001, 0x00000080),
    # 14: the pair large and distinct
    (0x2BC, 0x78, 0xFEEDFACE, 0x13579BDF, 0x2468ACE0, 0x0F0F0F0F, 0xF0F0F0F0),
    # 15: the x delta 2, the pair adjacent
    (0x1D6, 0x3D, 0x0A0B0C0D, 0x7F, 0x80, 0x12345678, 0x9ABCDEF0),
    # 16: tiny coordinates, the flags one bit apart
    (0x2D, 0x13, 0x89ABCDEF, 0x55555555, 0xAAAAAAAA, 1, 0x80000000),
)


def fixed_cases():
    """The shapes enumerated before the random ones."""
    return tuple(build(index + 1, *shape)
                 for index, shape in enumerate(SHAPES))


def make_case(rng, seed):
    """A shape drawn at random from the same safe family."""
    scenario = rng.randrange(6)
    if scenario == 0:                       # the boundary neighbourhood
        arg0 = rng.choice((0x1D2, 0x1D3, 0x1D4, 0x1D5, 0x1D6))
        arg1 = rng.choice((0x3A, 0x3B, 0x3C, 0x3D, 0x3E))
    elif scenario == 1:                     # the deltas negative
        arg0 = rng.randrange(X_BASE)
        arg1 = rng.randrange(Y_BASE)
    elif scenario == 2:                     # the large values
        big = (0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
               rng.randrange(1 << 31) | 0x7F000000)
        arg0 = rng.choice(big)
        arg1 = rng.choice(big)
    elif scenario == 3:                     # the zeros and ones
        arg0 = rng.choice((0, 1, MASK))
        arg1 = rng.choice((0, 1, MASK))
    elif scenario == 4:                     # the pair equal, mid-range args
        pair = rng.randrange(1 << 24) | 0x0A0B0C00
        arg0 = rng.randrange(1 << 16) | 0x00100000
        arg1 = rng.randrange(1 << 16) | 0x00200000
        ecx = edx = pair
    else:                                   # the full range
        arg0 = rng.randrange(1 << 32)
        arg1 = rng.randrange(1 << 32)
        ecx = rng.randrange(1 << 32)
        edx = rng.randrange(1 << 32)
    if scenario != 4:
        ecx = rng.randrange(1 << 32)
        edx = rng.randrange(1 << 32)
    arg2 = rng.randrange(1 << 32)
    flag_one = rng.choice((1, 4, rng.randrange(1 << 32)))
    flag_two = rng.choice((1, 4, rng.randrange(1 << 32)))
    return build(seed, arg0, arg1, arg2, ecx, edx, flag_one, flag_two)


def model(case, mutation=None):
    """What the entry should leave, from the disassembly and the case only."""
    inc = case["incoming"]
    arg0, arg1, arg2 = case["arg0"], case["arg1"], case["arg2"]
    ecx, edx = case["ecx"], case["edx"]
    f1, f2 = case["flag_one"] & MASK, case["flag_two"] & MASK

    # the block: dirty, then the real memset zeroes it, then the stores
    rec = bytearray(pattern(BLOCK_SIZE, (case["seed"] + 3) & 0x7F))
    if mutation != "memset_zero_skipped":
        rec = bytearray(BLOCK_SIZE)

    def store(off, value):
        rec[off:off + 4] = dword(value)

    # the tag, the flags OR, the pair and the three argument words
    if mutation != "tag_store_skipped":
        store(0, 8 if mutation == "tag_value_is_8" else KIND)
    if mutation == "flags_first_only":
        flags = f1
    elif mutation == "flags_second_only":
        flags = f2
    else:
        flags = f1 | f2
    if mutation != "flags_or_skipped":
        store(8, flags)
    at_cx, at_dx = (edx, ecx) if mutation == "pair_swap" else (ecx, edx)
    if mutation != "pair_ecx_store_skipped":
        store(0xC, at_cx)
    store(0x10, at_dx)
    if mutation != "arg0_store_skipped":
        store(0x14, arg0)
    if mutation != "arg1_store_skipped":
        store(0x18, arg1)
    store(0x1C, 0x506910 if mutation == "handler_video_wrong" else HANDLER_VIDEO)
    store(0x24, 0x506A40 if mutation == "handler_run_wrong" else HANDLER_RUN)
    if mutation == "zero28_is_ff":
        store(0x28, MASK)
    if mutation != "arg2_store_skipped":
        store(0x30 if mutation == "arg2_offset_is_30" else 0x34, arg2)
    if mutation == "word140_is_ff":
        store(0x140, MASK)

    # the two centering words, the halves rounding a negative delta up
    x_delta = (arg0 - (X_BASE - 1 if mutation == "ceil1_offset_is_1d3"
                       else X_BASE)) & MASK
    y_delta = (arg1 - (Y_BASE - 1 if mutation == "ceil2_offset_is_3b"
                       else Y_BASE)) & MASK
    x_half = ceil_half(x_delta)
    if mutation in ("ceil1_is_floor", "ceil1_sar_is_shr"):
        x_half = x_delta >> 1
    y_half = ceil_half(y_delta)
    if mutation in ("ceil2_is_floor", "ceil2_cdq_zeroed"):
        y_half = signed32(y_delta) >> 1
    x_center = (edx if mutation == "ceil1_adds_edx" else ecx) + x_half
    y_center = (ecx if mutation == "ceil2_adds_ecx" else edx) + y_half
    store(0x148, x_center)
    store(0x14C, y_center)

    block = bytes(rec) + pattern(BLOCK_SIZE + EDGE, (case["seed"] + 3) & 0x7F)[BLOCK_SIZE:]
    if mutation == "block_written_past":
        block = block[:-4] + dword(MASK)

    # the frame words the calls leave, relative to the entry ESP
    frame = bytearray(pattern(WINDOW, case["seed"]))
    if mutation == "below_edge_written":
        frame[0:4] = dword(MASK)

    def fw(off, value):
        frame[WINDOW + off:WINDOW + off + 4] = dword(value)

    fw(-4, 0 if mutation == "saved_ebp_word_lost" else inc["ebp"])
    fw(-8, 0 if mutation == "saved_ebx_word_lost" else inc["ebx"])
    fw(-0xC, inc["esi"])
    fw(-0x10, inc["edi"])
    fw(-0x14, 0)                       # PUSH 0, the alloc flag word
    fw(-0x18, LINE)                    # PUSH 0x23, the alloc line word
    fw(-0x1C, ALLOC_RET)               # the word the alloc CALL leaves
    fw(-0x14, BLOCK_SIZE)              # PUSH 0x150, the memset length
    fw(-0x18, 0)                       # PUSH 0, the memset fill
    if mutation != "memset_dst_word_lost":
        fw(-0x1C, BLOCK)               # PUSH ESI, the memset destination
    if mutation != "memset_ret_word_lost":
        fw(-0x20, MEMSET_RET)          # the word the memset CALL leaves
    fw(-0x24, edx)                     # the PUSH EDI the memset leaves: EDX, the pair
    if mutation != "append_arg_word_lost":
        fw(-0x14, BLOCK)               # PUSH ESI, the append argument
    if mutation != "append_ret_word_lost":
        fw(-0x18, APPEND_RET)          # the word the append CALL leaves

    above = bytearray(ABOVE)
    above[0:4] = dword(0 if mutation == "above_ret_word_lost" else emu.RET_MAGIC)
    above[4:8] = dword(arg0)
    above[8:0xC] = dword(arg1)
    above[0xC:0x10] = dword(arg2)

    # the calls the entry makes
    steps = []
    if mutation != "alloc_call_skipped":
        steps.append(("alloc",
                      0x14C if mutation == "alloc_size_wrong" else BLOCK_SIZE,
                      0x6DD010 if mutation == "alloc_tag_wrong" else TAG_ADDR,
                      0x22 if mutation == "alloc_line_wrong" else LINE,
                      1 if mutation == "alloc_flag_one" else 0))
    if mutation != "append_call_skipped":
        steps.append(("append",
                      BLOCK + 4 if mutation == "append_arg_wrong" else BLOCK))

    # the registers the RET keeps: EAX the block, ECX arg1, EDX the sign of
    # the y delta (the last CDQ), the saves restored
    edx_res = sign32((arg1 - Y_BASE) & MASK)
    if mutation == "edx_residual_zero":
        edx_res = 0
    elif mutation == "edx_residual_is_arg1":
        edx_res = arg1
    elif mutation == "ceil2_cdq_zeroed":
        edx_res = 0
    return {"calls": tuple(steps), "below": bytes(frame), "above": bytes(above),
            "block": block,
            "esp": ESP_AFTER_RET + 4 if mutation == "esp_off_by_four"
            else ESP_AFTER_RET,
            "eax": 0 if mutation == "eax_residual_zeroed" else BLOCK,
            "ebx": inc["ebx"] & MASK,
            "ecx": 0 if mutation == "ecx_residual_zeroed" else arg1 & MASK,
            "edx": edx_res & MASK,
            "esi": inc["esi"] & MASK, "edi": inc["edi"] & MASK,
            "ebp": inc["ebp"] & MASK}


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, (bytes, tuple)) and isinstance(want, (bytes, tuple)):
        if len(got) == len(want):
            for index in range(len(got)):
                if isinstance(got[index], (bytes, tuple)):
                    if got[index] != want[index]:
                        return describe(f"{key}[{index}]", got[index], want[index])
                elif got[index] != want[index]:
                    return (f"{key}[{index}]: got={got[index]!r} want={want[index]!r}"
                            if key == "calls" else
                            f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                            f"want=0x{want[index]:02x}")
        return f"{key}: length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"{key}: got=0x{got:08x} want=0x{want:08x}"
    return f"{key}: got={got!r} want={want!r}"


class Rig:
    """One emulator with the allocator and the append hooked; each case
    refills the fake block, the two flag globals and the stack sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in ((STOCK_HEAD_AT, STOCK_HEAD, "head"),
                                (ALLOC_CALL_AT, ALLOC_CALL, "alloc call"),
                                (MEMSET_CALL_AT, MEMSET_CALL, "memset call"),
                                (APPEND_CALL_AT, APPEND_CALL, "append call"),
                                (STOCK_TAIL_AT, STOCK_TAIL, "tail")):
            if bytes(machine.read(at, len(stock))) != stock:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(stock)} "
                                 f"{what} bytes the oracle rebuilds")
        self.case = None
        self.seen = []
        machine.hook(ALLOC, self.alloc_call, 2)
        machine.hook(APPEND, self.append_call, 1)

    # ---- the hooks ----------------------------------------------------
    def alloc_call(self, e):
        """Take the debug allocator: the size in ECX, the tag in EDX, the
        line and the flag pushed."""
        size = e.mu.reg_read(UC_X86_REG_ECX)
        tag_at = e.mu.reg_read(UC_X86_REG_EDX)
        tag = bytes(e.mu.mem_read(tag_at, len(TAG)))
        if tag != TAG:
            raise SystemExit(f"alloc tag {tag!r} at {tag_at:#x} is not {TAG!r}")
        self.seen.append(("alloc", size, tag_at, e.arg(0), e.arg(1)))
        return BLOCK

    def append_call(self, e):
        """Take the control-list append: the one pushed word."""
        self.seen.append(("append", e.arg(0)))
        return 0

    # ---- one case -----------------------------------------------------
    def run(self, case):
        """A case dict: call the entry and read back what it left."""
        machine = self.machine
        mu = machine.mu
        self.case = case
        self.seen = []
        mu.mem_write(BLOCK, pattern(BLOCK_SIZE + EDGE, (case["seed"] + 3) & 0x7F))
        machine.w32(FLAG_ONE, case["flag_one"])
        machine.w32(FLAG_TWO, case["flag_two"])
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, case["seed"]))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE, (case["seed"] + 1) & 0x7F))
        machine.call(FUNC, case["arg0"], case["arg1"], case["arg2"],
                     ecx=case["ecx"], edx=case["edx"],
                     regs=dict(case["incoming"]), limit=CALL_LIMIT)
        result = {"calls": tuple(self.seen),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, ABOVE)),
                  "block": bytes(mu.mem_read(BLOCK, BLOCK_SIZE + EDGE)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                          "UC_X86_REG_" + name.upper()))) for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the cases and return the first difference, or None."""
    rig = Rig(exe)
    fixed = fixed_cases()
    rng = random.Random(seed)
    for number in range(1, count + 1):
        case = fixed[number - 1] if number <= len(fixed) else make_case(rng, number)
        try:
            got = rig.run(case)
        except SystemExit as err:
            return (f"case {number} FUN_{FUNC:08x} seed=0x{case['seed']:02x} "
                    f"script error: {err}")
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case['seed']:02x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        parser.error("--count must be at least 1")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not the game.exe 1.14d this oracle reads")
    if args.mutation_check:
        difference = check(exe, args.seed, max(args.count, 12))
        if difference is not None:
            raise SystemExit(f"FAIL the stock model differs: {difference}")
        for mutation in MUTATIONS:
            found = check(exe, args.seed, max(args.count, 12), mutation)
            if found is None:
                print(f"FAIL mutation {mutation} not caught")
                return 1
            print(f"caught {mutation}: {found}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x} {NAME}")
        return 0
    found = check(exe, args.seed, args.count)
    if found is not None:
        print(found)
        return 1
    fixed = len(fixed_cases())
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({min(fixed, args.count)} of them fixed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())