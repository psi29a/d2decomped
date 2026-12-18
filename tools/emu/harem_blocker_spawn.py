# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_0059b710 of game.exe 1.14d, the harem blocker spawn, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python harem_blocker_spawn.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0059b710

`FUN_0059b710` (191 bytes, 0x59b710..0x59b7ce) takes the type 0xb chain
entry in ECX and the event in EDX (its one caller `FUN_005449e0` at
0x544acf passes both after the walk; bare `RET`, no stack word):

    0059b710  PUSH EBP / MOV EBP,ESP / SUB ESP,0x8 / PUSH EBX / PUSH ESI / PUSH EDI
    0059b719  LEA EAX,[EBP-0x8]                 ; the x/y pair of frame slots
    0059b71c  MOV EDI,EDX                       ; the event
    0059b71e  PUSH EAX / PUSH EDI
    0059b71f  MOV EBX,ECX                       ; the chain entry
    0059b721  MOV ESI,[EBX+0x18]                ; the blocker record
    0059b725  CALL 0x00620870                   ; unit_pos(event, out x y)
    0059b72a  CMP byte ptr [ESI+0xe],0x0        ; Drognan's hint fired?
    0059b72e  JNZ 0x0059b7c8                    ; yes: the epilogue
    0059b734  CMP byte ptr [ESI+0x11],0x0       ; a blocker already spawned?
    0059b738  JNZ 0x0059b7c8                    ; yes: the epilogue
    0059b73e  MOV word ptr [ESI+0x40],0x0       ; the timer word
    0059b744  MOV ECX,[EBP-0x8] ; ADD ECX,-0x2  ; x - 2
    0059b74e  MOV [ESI+0x20],ECX
    0059b751  MOV EDX,[EBP-0x4] ; ADD EDX,-0x1  ; y - 1
    0059b75a  MOV [ESI+0x24],EDX
    0059b747  PUSH 0x0 / PUSH 0x0 / PUSH 0x1 / PUSH EDI
    0059b75d  CALL 0x00620bb0                   ; unit_roomtype(event, 1, 0, 0)
    0059b762  MOV ECX,[ESI+0x24] ; MOV EDX,[ESI+0x20]
    0059b768  PUSH EAX                          ; the roomtype answer
    0059b769  MOV EAX,[EBX+0x4]
    0059b76c  PUSH EAX                          ; the entry's +0x4 word
    0059b76d  PUSH ECX ; PUSH EDX               ; y - 1, then x - 2
    0059b76f  MOV EDX,0x13e ; MOV ECX,0x2
    0059b779  CALL 0x00555230                   ; the object maker, class 0x13e
    0059b77e  TEST EAX,EAX
    0059b780  JNZ 0x0059b7b4                    ; spawned: the flag block
    0059b782  MOV EAX,[EBP-0x4]
    0059b78c  MOV [ESI+0x24],EAX                ; the raw y back
    0059b78b  PUSH 0x0 / PUSH 0x0 / PUSH 0x1 / PUSH EDI
    0059b78f  CALL 0x00620bb0                   ; unit_roomtype again
    0059b794  MOV ECX,[EBX+0x4] ; PUSH ECX
    0059b797  MOV EDX,[ESI+0x24]                ; the raw y
    0059b79a  PUSH EAX                          ; the roomtype answer
    0059b79b  MOV EAX,[ESI+0x20]                ; x - 2
    0059b79e  PUSH ECX
    0059b79f  PUSH EDX
    0059b7a0  PUSH EAX
    0059b7a1  MOV EDX,0x13e ; MOV ECX,0x2
    0059b7ab  CALL 0x00555230                   ; the maker at the raw spot
    0059b7b0  TEST EAX,EAX
    0059b7b2  JZ 0x0059b7c8                     ; still no object: the epilogue
    0059b7b4  OR dword ptr [EAX+0xc4],0x3000000 ; the spawned object's flags
    0059b7be  MOV byte ptr [ESI+0x11],0x1       ; the spawned marker
    0059b7c2  MOV EAX,[EAX+0xc]                 ; its +0xc word
    0059b7c5  MOV [ESI+0x38],EAX                ; recorded in the record
    0059b7c8  POP EDI / POP ESI / POP EBX / MOV ESP,EBP / POP EBP / RET

The three helpers are hooked as recorders (the stub writes only EAX, ESP and
the return word, so ECX, EDX, EBX, ESI and EDI survive the call): unit_pos
(`FUN_00620870`, names.tsv: the x/y pair written through the out pointer),
unit_roomtype (`FUN_00620bb0`, names.tsv) and the object maker
(`FUN_00555230`, the unit maker items.md and monsters.md describe; here
fastcall type 2, class 0x13e, four stack words). What this claims is the
function itself: the gate on the record's +0xe and +0x11 bytes, the timer
word zeroing, the x - 2 / y - 1 stores at +0x20 / +0x24, the two maker
attempts (the second at the raw y), the flag OR at +0xc4, the +0x11 marker
and the +0xc word recorded at +0x38, the frame words the calls leave and
the registers the RET keeps per path.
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

FUNC = 0x59B710
NAME = "harem_blocker_spawn"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec83ec08535657")          # frame + PUSH EBX/ESI/EDI
GATE1_AT = FUNC + 0x1A                               # 0x59b72a
GATE1 = bytes.fromhex("807e0e000f85")                # CMP byte [ESI+0xe],0; JNZ
GATE2_AT = FUNC + 0x24                               # 0x59b734
GATE2 = bytes.fromhex("807e11000f85")                # CMP byte [ESI+0x11],0; JNZ
WORD40_AT = FUNC + 0x2E                              # 0x59b73e
WORD40 = bytes.fromhex("66c746400000")               # MOV word [ESI+0x40],0
TAIL_AT = FUNC + 0xB8                                # 0x59b7c8
TAIL = bytes.fromhex("5f5e5b8be55dc3")               # POP EDI/ESI/EBX, RET
UNIT_POS = 0x620870          # unit_pos(unit, out x y), two stack words
ROOMTYPE = 0x620BB0          # unit_roomtype, four stack words
MAKER = 0x555230             # the object maker, fastcall + four stack words
TYPE = 2                     # MOV ECX,0x2 before both maker calls
CLASS_ID = 0x13E             # MOV EDX,0x13e
OR_MASK = 0x3000000          # OR [EAX+0xc4],0x3000000
CTX = 0x24100000             # the fake type 0xb chain entry
CTX_SIZE = 0x20
CTX_WORD4 = 0x4              # the entry's +0x4 word, a maker stack word
CTX_REC = 0x18               # the entry's +0x18, the blocker record pointer
REC = 0x24110000             # the fake blocker record
REC_SIZE = 0x48
REC_X = 0x20                 # the spawn x (player x - 2)
REC_Y = 0x24                 # the spawn y (player y - 1, then the raw y)
REC_GUID = 0x38              # the spawned object's +0xc word
REC_TIMER = 0x40             # the timer word, zeroed
REC_HINT = 0xE               # the gate byte, Drognan's hint
REC_DONE = 0x11              # the gate byte, a blocker already spawned
EVENT = 0x24120000           # the fake event
EVENT_SIZE = 0x20
SP1 = 0x24200000             # the fake spawned objects
SP2 = 0x24300000
SP_SIZE = 0xC8
SP_FLAGS = 0xC4              # the OR target
SP_WORD = 0xC                # the word recorded at REC+0x38
EDGE = 0x10                  # the bytes read on either side
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                      # the return word, no stack arg
ESP_AFTER_RET = ENTRY_ESP + 4                # RET pops the return word
X_SLOT = ENTRY_ESP - 0xC                     # the frame's x slot, [EBP-0x8]
Y_SLOT = ENTRY_ESP - 8                       # the frame's y slot, [EBP-0x4]
POS_RET = FUNC + 0x1A                        # the word CALL 0x620870 leaves
ROOM1_RET = FUNC + 0x52                      # the word the first room CALL leaves
MAKE1_RET = FUNC + 0x6E                      # the word the first maker CALL leaves
ROOM2_RET = FUNC + 0x84                      # the word the second room CALL leaves
MAKE2_RET = FUNC + 0xA0                      # the word the second maker CALL leaves
WINDOW = 0x30                                # the frame below the entry ESP
ABOVE = 8                                    # the caller side of the entry ESP
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
BLOCKS = ((CTX, CTX_SIZE + EDGE), (REC, REC_SIZE + EDGE),
          (EVENT, EVENT_SIZE + EDGE), (SP1, SP_SIZE + EDGE),
          (SP2, SP_SIZE + EDGE))
NAMES = ("ctxb", "recb", "eventb", "sp1b", "sp2b")
OBSERVABLES = NAMES + ("below", "above", "calls", "esp") + REGISTERS

MUTATIONS = ("pos_call_skipped", "pos_args_recorded_wrong", "pos_ans_zeroed",
             "pos_ret_word_lost", "pos_arg_words_lost",
             "x_slot_word_lost", "y_slot_word_lost",
             "gate_hint_ignored", "gate_done_ignored",
             "gate_hint_offset_is_f", "gate_done_offset_is_10",
             "word40_zero_skipped", "word40_zero_is_ff",
             "rec_x_minus_1", "rec_y_minus_2",
             "rec_x_store_skipped", "rec_y_store_skipped",
             "rec_x_offset_1c", "rec_y_offset_28",
             "room_call_skipped", "room_args_recorded_wrong",
             "room_ans_zeroed",
             "make_call_skipped", "make_type_is_1", "make_class_is_13d",
             "make_xy_swapped", "make_ctx4_zeroed",
             "make_arg_words_lost", "make_ret_word_lost",
             "make_first_fail_still_succeeds", "second_attempt_skipped",
             "second_y_not_restored", "second_make_args_order",
             "or_skipped", "or_mask_is_1000000", "or_offset_is_c8",
             "flag_done_skipped", "flag_done_value_2",
             "guid_store_skipped", "guid_is_spawn_ptr",
             "eax_success_zeroed", "ecx_residual_zeroed",
             "edx_residual_is_event",
             "esi_not_kept", "edi_not_kept", "ebx_not_kept",
             "esp_off_by_four", "saved_ebp_word_lost",
             "below_edge_written", "above_ret_word_lost",
             "ctx_block_written_past", "rec_block_written_past",
             "sp_block_written_past")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def byte_at(word, offset):
    """The byte at `offset` (0..3) of a little-endian dword."""
    return (word >> (8 * offset)) & 0xFF


def byte_set(word, offset, value):
    """`offset` (0..3) of the dword set to `value`, the other bytes kept."""
    keep = ~(0xFF << (8 * offset)) & MASK
    return (word & keep) | ((value & 0xFF) << (8 * offset))


class Mem:
    """The fake blocks as plain dwords."""

    def __init__(self, words):
        self.words = dict(words)

    def r32(self, address):
        return self.words.get(address, 0)

    def w32(self, address, value):
        self.words[address] = value & MASK

    def block(self, base, size):
        return b"".join(dword(self.r32(base + offset))
                        for offset in range(0, size, 4))


class Script:
    """A scripted answer list. The rig is strict (the case must fit the
    flow); the model clamps at the end so a planted bug diverges in the
    observables instead of raising."""

    def __init__(self, values, strict=False, label="script"):
        self.values = list(values)
        self.index = 0
        self.strict = strict
        self.label = label

    def take(self):
        if self.index < len(self.values):
            value = self.values[self.index]
        elif self.strict:
            raise SystemExit(f"{self.label} script of {len(self.values)} exhausted")
        elif not self.values:
            return 0
        else:
            value = self.values[-1]
        self.index += 1
        return value


def incoming_of(seed):
    """The registers the entry sees: the chain entry in ECX, the event in
    EDX, and non-zero values for the rest (EBX, ESI, EDI, EBP come back as
    they went in; EAX and the frame expose what the paths leave)."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": CTX, "edx": EVENT,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def image(case):
    """The dwords a case puts in the fake blocks."""
    words = {}
    for base, size in BLOCKS:
        block = pattern(size, (case["seed"] + base // 0x10000) & 0x7F)
        for offset in range(0, size, 4):
            words[base + offset] = int.from_bytes(block[offset:offset + 4], "little")
    words[CTX + CTX_WORD4] = case["ctx4"]
    words[CTX + CTX_REC] = REC
    words[REC + 0xC] = byte_set(words[REC + 0xC], 2, case["hint0"])
    words[REC + 0x10] = byte_set(words[REC + 0x10], 1, case["done0"])
    words[REC + REC_TIMER] = (words[REC + REC_TIMER] & 0xFFFF0000) | case["timer0"]
    words[SP1 + SP_WORD] = case["guid1"]
    words[SP2 + SP_WORD] = case["guid2"]
    return Mem(words)


def build(seed, hint0, done0, timer0, ctx4, pos_ans, x, y, rooms, spawns,
          guid1, guid2):
    """One case: the two gate bytes and the timer word of the record, the
    entry's +0x4 word, the unit_pos answer and the x/y pair it writes, the
    unit_roomtype answers, the maker answers (spawn pointers or 0) and the
    +0xc words of the two fake spawned objects."""
    case = {"seed": seed, "incoming": incoming_of(seed),
            "hint0": hint0, "done0": done0, "timer0": timer0, "ctx4": ctx4,
            "pos_ans": pos_ans, "x": x, "y": y,
            "rooms": list(rooms), "spawns": list(spawns),
            "guid1": guid1, "guid2": guid2}
    case["mem"] = image(case)
    return case


SHAPES = (
    # (hint0, done0, timer0, ctx4, pos_ans, x, y, rooms, spawns, guid1, guid2)
    # 1: the hint byte gates, the position still fetched
    (1, 0, 0, 0x0A0B0C01, 0x77, 0x0A1B2C00, 0x0D1E2F00, [], [], 0, 0),
    # 2: the spawned marker gates
    (0, 1, 0x1234, 0x0A0B0C02, 0x77, 0x0A1B2C01, 0x0D1E2F01, [], [], 0, 0),
    # 3: the first maker call succeeds
    (0, 0, 0xABCD, 0x0A0B0C03, 1, 0x0A1B2C10, 0x0D1E2F10, [5], [SP1],
     0x00510001, 0),
    # 4: the first fails, the second (raw y) succeeds
    (0, 0, 0, 0x0A0B0C04, 1, 0x0A1B2C20, 0x0D1E2F20, [5, 7], [0, SP2],
     0, 0x00510002),
    # 5: both attempts fail
    (0, 0, 0, 0x0A0B0C05, 1, 0x0A1B2C30, 0x0D1E2F30, [5, 7], [0, 0], 0, 0),
    # 6: the large values on both sides of the 0x80 byte boundary
    (0, 0, 0x7F7F, 0x7F7F7F7F, 1, 0x7F7F7F00, 0x7F7F7F80, [9], [SP2],
     0x7F7F7F7F, 0),
    # 7: the x - 2 and y - 1 stores wrap
    (0, 0, 0, 0x0A0B0C07, 1, 1, 0, [5], [SP1], 0x00510007, 0),
    # 8: the timer word starts set, then zeroed
    (0, 0, 0xBEEF, 0x0A0B0C08, 1, 0x0A1B2C40, 0x0D1E2F40, [5], [SP1],
     0x00510008, 0x00510009),
    # 9: the entry's +0x4 word is 0
    (0, 0, 0, 0, 1, 0x0A1B2C50, 0x0D1E2F50, [5], [SP1], 0x0051000A, 0),
    # 10: the roomtype answers differ between the two calls
    (0, 0, 0, 0x0A0B0C0B, 1, 0x0A1B2C60, 0x0D1E2F60, [1, 2], [0, SP2],
     0, 0x0051000C),
    # 11: the spawned object's +0xc word is 0
    (0, 0, 0, 0x0A0B0C0C, 1, 0x0A1B2C70, 0x0D1E2F70, [5], [SP1], 0, 0),
    # 12: the position is 0, 0
    (0, 0, 0, 0x0A0B0C0D, 1, 0, 0, [5], [SP1], 0x0051000E, 0),
    # 13: the unit_pos answer is large
    (0, 0, 0, 0x0A0B0C0E, 0x7F7F7F7F, 0x0A1B2C80, 0x0D1E2F80, [5], [SP1],
     0x0051000F, 0),
    # 14: x and y equal, the second attempt's spot differs only in y
    (0, 0, 0, 0x0A0B0C10, 1, 0x0A1B2C90, 0x0A1B2C90, [5, 7], [0, SP1],
     0x00510011, 0),
    # 15: the timer word 0xFFFF, the adjacent bytes of the dword kept
    (0, 0, 0xFFFF, 0x0A0B0C11, 1, 0x0A1B2CA0, 0x0D1E2FA0, [5], [SP1],
     0x00510012, 0),
    # 16: the second attempt succeeds at the raw y
    (0, 0, 0, 0x0A0B0C12, 1, 0x7F7F7F7F, 0x0D1E2FB0, [3, 4], [0, SP2],
     0, 0x00510013),
)


def fixed_cases():
    """The shapes enumerated before the random ones."""
    return tuple(build(index + 1, *shape)
                 for index, shape in enumerate(SHAPES))


def make_case(rng, seed):
    """A shape drawn at random from the same safe family."""
    scenario = rng.randrange(8)
    timer0 = rng.randrange(1 << 16)
    ctx4 = rng.randrange(1 << 24) | 0x0A0B0C00
    pos_ans = rng.randrange(1 << 24)
    if scenario == 0:                       # a gate byte, the hint or the marker
        other = rng.randrange(1 << 24)
        if rng.randrange(2):
            return build(seed, 1, rng.randrange(2), timer0, ctx4, pos_ans,
                         other, other, [], [], 0, 0)
        return build(seed, rng.randrange(2), 1, timer0, ctx4, pos_ans,
                     other, other, [], [], 0, 0)
    x = rng.randrange(1 << 24) | 0x0A1B0C00
    y = rng.randrange(1 << 24) | 0x0D1E2F00
    if scenario == 1:                       # the first maker call succeeds
        return build(seed, 0, 0, timer0, ctx4, pos_ans, x, y,
                     [rng.randrange(1 << 8)], [SP1], rng.randrange(1 << 24), 0)
    if scenario == 2:                       # the second succeeds
        return build(seed, 0, 0, timer0, ctx4, pos_ans, x, y,
                     [rng.randrange(1 << 8), rng.randrange(1 << 8)],
                     [0, SP2], 0, rng.randrange(1 << 24))
    if scenario == 3:                       # both attempts fail
        return build(seed, 0, 0, timer0, ctx4, pos_ans, x, y,
                     [rng.randrange(1 << 8), rng.randrange(1 << 8)],
                     [0, 0], 0, 0)
    if scenario == 4:                       # the values near the 0x80 boundary
        edge = rng.choice((0, 1, 2, 0x7F, 0x80, 0xFF))
        return build(seed, 0, 0, timer0, ctx4, pos_ans,
                     (edge << 24) | 0x001B2C00, (edge << 24) | 0x001E2F00,
                     [rng.randrange(1 << 8)], [SP1], rng.randrange(1 << 24), 0)
    if scenario == 5:                       # the stores wrap
        return build(seed, 0, 0, timer0, ctx4, pos_ans,
                     rng.choice((0, 1)), rng.choice((0, 1)),
                     [rng.randrange(1 << 8)], [SP1], rng.randrange(1 << 24), 0)
    if scenario == 6:                       # the roomtype answers differ
        return build(seed, 0, 0, timer0, ctx4, pos_ans, x, y,
                     [rng.randrange(1 << 8), rng.randrange(1 << 8)],
                     [0, rng.choice((SP1, SP2))], 0, rng.randrange(1 << 24))
    # the hint byte set with a large position answer
    return build(seed, 1, 0, timer0, ctx4, 0x7F7F7F7F, x, y, [], [], 0, 0)


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case only."""
    inc = case["incoming"]
    mem = image(case)
    steps = []
    frame = bytearray(pattern(WINDOW, case["seed"]))
    above = bytearray(pattern(ABOVE, (case["seed"] + 1) & 0x7F))
    above[0:4] = dword(0 if mutation == "above_ret_word_lost" else emu.RET_MAGIC)
    if mutation == "below_edge_written":
        frame[0:4] = dword(MASK)

    def fw(off, value):
        frame[WINDOW + off:WINDOW + off + 4] = dword(value)

    rooms = Script(case["rooms"])
    spawns = Script(case["spawns"])

    def finish(eax, ecx, edx):
        """The observables a path leaves: the epilogue has run (RET popped
        the return word), the registers as the RET keeps them."""
        whole = {"below": bytes(frame), "above": bytes(above), "calls": steps,
                 "esp": ESP_AFTER_RET + 4 if mutation == "esp_off_by_four"
                 else ESP_AFTER_RET}
        for name, (base, size) in zip(NAMES, BLOCKS, strict=False):
            whole[name] = mem.block(base, size)
        if mutation == "ctx_block_written_past":
            block = bytearray(mem.block(CTX, CTX_SIZE + EDGE))
            block[CTX_SIZE:CTX_SIZE + 4] = dword(MASK)
            whole["ctxb"] = bytes(block)
        if mutation == "rec_block_written_past":
            block = bytearray(mem.block(REC, REC_SIZE + EDGE))
            block[REC_SIZE:REC_SIZE + 4] = dword(MASK)
            whole["recb"] = bytes(block)
        if mutation == "sp_block_written_past":
            block = bytearray(mem.block(SP1, SP_SIZE + EDGE))
            block[SP_SIZE:SP_SIZE + 4] = dword(MASK)
            whole["sp1b"] = bytes(block)
        whole.update({"eax": eax & MASK,
                      "ebx": 0 if mutation == "ebx_not_kept" else inc["ebx"] & MASK,
                      "ecx": 0 if mutation == "ecx_residual_zeroed" else ecx & MASK,
                      "edx": edx & MASK,
                      "esi": 0 if mutation == "esi_not_kept" else inc["esi"] & MASK,
                      "edi": 0 if mutation == "edi_not_kept" else inc["edi"] & MASK,
                      "ebp": inc["ebp"] & MASK})
        if mutation == "edx_residual_is_event":
            whole["edx"] = inc["edx"] & MASK
        return whole

    def gate_exit():
        # EAX is the unit_pos answer, ECX the chain entry, EDX the event
        return finish(0 if mutation == "pos_ans_zeroed" else case["pos_ans"],
                      CTX, EVENT)

    def spawned(sp):
        """The flag block: the OR at +0xc4, the marker, the recorded word."""
        if mutation != "or_skipped":
            at = sp + 0xC8 if mutation == "or_offset_is_c8" else sp + SP_FLAGS
            mask = 0x1000000 if mutation == "or_mask_is_1000000" else OR_MASK
            mem.w32(at, mem.r32(at) | mask)
        if mutation != "flag_done_skipped":
            word = mem.r32(rec + 0x10)
            mem.w32(rec + 0x10, byte_set(word, 1,
                                         2 if mutation == "flag_done_value_2" else 1))
        if mutation != "guid_store_skipped":
            guid = sp if mutation == "guid_is_spawn_ptr" else mem.r32(sp + SP_WORD)
            mem.w32(rec + REC_GUID, guid)
        eax = mem.r32(sp + SP_WORD)
        if mutation == "eax_success_zeroed":
            eax = 0
        return finish(eax, 0 if mutation == "ecx_residual_zeroed" else 2,
                      CLASS_ID)

    # PUSH EBP; the frame base, then the three saves
    fw(-4, 0 if mutation == "saved_ebp_word_lost" else inc["ebp"])
    fw(-0x10, inc["ebx"])
    fw(-0x14, inc["esi"])
    fw(-0x18, inc["edi"])
    # unit_pos(event, the frame's x/y pair), 0x59b725
    if mutation != "pos_call_skipped":
        out = Y_SLOT if mutation == "pos_args_recorded_wrong" else X_SLOT
        unit = X_SLOT if mutation == "pos_args_recorded_wrong" else EVENT
        steps.append(("pos", unit, out))
        if mutation != "pos_arg_words_lost":
            fw(-0x1C, out)
            fw(-0x20, unit)
        if mutation != "pos_ret_word_lost":
            fw(-0x24, POS_RET)
        if mutation != "x_slot_word_lost":
            fw(-0xC, case["x"])
        if mutation != "y_slot_word_lost":
            fw(-8, case["y"])
    rec = mem.r32(CTX + CTX_REC)
    hint_at = 0xF if mutation == "gate_hint_offset_is_f" else REC_HINT
    done_at = 0x10 if mutation == "gate_done_offset_is_10" else REC_DONE
    hint_off, done_off = hint_at % 4, done_at % 4
    hint_word = mem.r32(rec + hint_at - hint_off)
    done_word = mem.r32(rec + done_at - done_off)
    if (byte_at(hint_word, hint_off) and mutation != "gate_hint_ignored"
            or byte_at(done_word, done_off) and mutation != "gate_done_ignored"):
        return gate_exit()
    # the timer word, then the spawn spot at x - 2 / y - 1
    if mutation != "word40_zero_skipped":
        old = mem.r32(rec + REC_TIMER)
        mem.w32(rec + REC_TIMER, (old & 0xFFFF0000)
                | (0xFF if mutation == "word40_zero_is_ff" else 0))
    x = case["x"]
    y = case["y"]
    xm = (x - 2) & MASK          # ADD ECX,-0x2 wraps at 0
    ym = (y - 1) & MASK
    if mutation == "rec_x_minus_1":
        xm = (x - 1) & MASK
    if mutation == "rec_y_minus_2":
        ym = (y - 2) & MASK
    if mutation != "rec_x_store_skipped":
        at = rec + 0x1C if mutation == "rec_x_offset_1c" else rec + REC_X
        mem.w32(at, xm)
    if mutation != "rec_y_store_skipped":
        at = rec + 0x28 if mutation == "rec_y_offset_28" else rec + REC_Y
        mem.w32(at, ym)
    # unit_roomtype(event, 1, 0, 0), 0x59b75d
    room_args = (EVENT, 1, 0, 0)
    if mutation == "room_args_recorded_wrong":
        room_args = (EVENT, 0, 0, 0)
    if mutation != "room_call_skipped":
        steps.append(("room",) + room_args)
        fw(-0x2C, ROOM1_RET)       # the maker CALL overwrites this slot later
    room1 = rooms.take()
    if mutation == "room_ans_zeroed":
        room1 = 0
    # the maker at x - 2 / y - 1, 0x59b779
    make_type = 1 if mutation == "make_type_is_1" else TYPE
    make_class = 0x13D if mutation == "make_class_is_13d" else CLASS_ID
    x_arg, y_arg = xm, ym
    if mutation == "make_xy_swapped":
        x_arg, y_arg = ym, xm
    ctx4 = mem.r32(CTX + CTX_WORD4)
    if mutation == "make_ctx4_zeroed":
        ctx4 = 0
    if mutation != "make_call_skipped":
        steps.append(("make", make_type, make_class, x_arg, y_arg, ctx4, room1))
        if mutation != "make_arg_words_lost":
            fw(-0x1C, room1)
            fw(-0x20, ctx4)
            fw(-0x24, y_arg)
            fw(-0x28, x_arg)
        if mutation != "make_ret_word_lost":
            fw(-0x2C, MAKE1_RET)
    sp = spawns.take()
    if sp or mutation == "make_first_fail_still_succeeds":
        return spawned(sp)
    if mutation == "second_attempt_skipped":
        return finish(sp, 2 if mutation != "ecx_residual_zeroed" else 0,
                      CLASS_ID)
    # the raw y back, unit_roomtype again, the maker at x - 2 / raw y
    mem.w32(rec + REC_Y, ym if mutation == "second_y_not_restored" else y)
    if mutation != "room_call_skipped":
        steps.append(("room",) + room_args)
        fw(-0x2C, ROOM2_RET)
    room2 = rooms.take()
    if mutation == "room_ans_zeroed":
        room2 = 0
    if mutation != "make_call_skipped":
        make_words = (room2, ctx4, y, xm)
        if mutation == "second_make_args_order":
            make_words = (ctx4, room2, y, xm)
        steps.append(("make", make_type, make_class, xm, y, ctx4, room2))
        if mutation != "make_arg_words_lost":
            fw(-0x1C, make_words[0])
            fw(-0x20, make_words[1])
            fw(-0x24, make_words[2])
            fw(-0x28, make_words[3])
        if mutation != "make_ret_word_lost":
            fw(-0x2C, MAKE2_RET)
    sp2 = spawns.take()
    if sp2 == 0:
        return finish(0, 2 if mutation != "ecx_residual_zeroed" else 0,
                      CLASS_ID)
    return spawned(sp2)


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
    """One emulator with the three helpers hooked; each case refills the
    fake blocks and the frame sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in ((STOCK_AT, STOCK, "head"),
                                (GATE1_AT, GATE1, "hint gate"),
                                (GATE2_AT, GATE2, "marker gate"),
                                (WORD40_AT, WORD40, "timer"),
                                (TAIL_AT, TAIL, "tail")):
            if bytes(machine.read(at, len(stock))) != stock:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(stock)} "
                                 f"{what} bytes the oracle rebuilds")
        self.case = None
        self.seen = []
        machine.hook(UNIT_POS, self.pos_call, 2)
        machine.hook(ROOMTYPE, self.room_call, 4)
        machine.hook(MAKER, self.make_call, 4)

    # ---- the hooks ----------------------------------------------------
    def pos_call(self, h):
        """Take unit_pos: the event and the out pointer (the out pointer was
        pushed first, so it is the second stack word); write the case's x/y
        pair through it."""
        out = h.arg(1)
        self.seen.append(("pos", h.arg(0), out))
        self.machine.w32(out, self.case["x"])
        self.machine.w32(out + 4, self.case["y"])
        return self.case["pos_ans"]

    def room_call(self, h):
        """Take unit_roomtype: the event and its three words."""
        self.seen.append(("room", h.arg(0), h.arg(1), h.arg(2), h.arg(3)))
        return self.rooms.take()

    def make_call(self, h):
        """Take the maker: the fastcall type/class and the four stack
        words."""
        self.seen.append(("make",
                          h.mu.reg_read(UC_X86_REG_ECX),
                          h.mu.reg_read(UC_X86_REG_EDX),
                          h.arg(0), h.arg(1), h.arg(2), h.arg(3)))
        return self.spawns.take()

    # ---- one case -----------------------------------------------------
    def run(self, case):
        """A case dict: call the entry and read back what it left."""
        machine = self.machine
        mu = machine.mu
        self.case = case
        self.seen = []
        self.rooms = Script(case["rooms"], strict=True, label="rooms")
        self.spawns = Script(case["spawns"], strict=True, label="spawns")
        for base, size in BLOCKS:
            mu.mem_write(base, case["mem"].block(base, size))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, case["seed"]))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE, (case["seed"] + 1) & 0x7F))
        machine.call(FUNC, limit=2_000_000, regs=dict(case["incoming"]))
        result = {"calls": list(self.seen),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, ABOVE)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        for name, (base, size) in zip(NAMES, BLOCKS, strict=False):
            result[name] = bytes(mu.mem_read(base, size))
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
