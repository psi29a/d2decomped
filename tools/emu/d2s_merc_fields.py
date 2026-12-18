# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_00568e60 of game.exe 1.14d, the d2s merc fields, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python d2s_merc_fields.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00568e60

`FUN_00568e60` (179 bytes, 0x568e60..0x568f12) takes the player record in
`ECX`, an id in `EDX` and one stack word, the pointer to the header block
being built (the d2s header of `FUN_00568f20`, d2s-header.md:23):

    00568e60  PUSH EBP / MOV EBP,ESP / PUSH ECX / PUSH EBX / PUSH ESI / PUSH EDI
    00568e67  PUSH 0x1 / PUSH 0x7
    00568e6b  MOV EBX,EDX                       ; the id
    00568e6d  MOV ESI,ECX                       ; the record
    00568e6f  CALL 0x574ec0                     ; the owner's hireling
    00568e74  MOV EDI,EAX / TEST EDI,EDI
    00568e78  JZ 0x568f0a                       ; no hired merc: nothing written
    00568e7e  MOV EDX,[EDI+0xc]
    00568e81  MOV ECX,EBX                       ; the id
    00568e83  CALL 0x574bd0                     ; the data record
    00568e88  PUSH 0x0 / PUSH 0xc / PUSH EDI
    00568e8d  MOV EBX,EAX
    00568e8f  CALL 0x625480                     ; unit_stat_value(merc, 0xc, 0)
    00568e94  MOV ECX,[ESI+0x70]                ; the record's expansion word
    00568e97  PUSH EAX                          ; the stat 0xc answer
    00568e98  MOV EAX,[EBX+0x8]                 ; the data record's class, whole dword
    00568e9b  PUSH EAX / PUSH ECX
    00568e9d  CALL 0x6562f0                     ; the Hireling.txt row
    00568ea2  TEST EAX,EAX
    00568ea4  MOV [EBP-0x4],EAX                 ; the saved row (over the saved ECX)
    00568ea7  JZ 0x568f0a                       ; a null row writes nothing
    00568ea9  MOV EDX,[EBX]                     ; the seed
    00568eab  MOV ESI,[EBP+0x8]                 ; the header block
    00568eae  MOV [ESI+0xb3],EDX                ; the seed
    00568eb4  MOVZX EAX,word [EBX+0x4]          ; the name index
    00568eb8  PUSH 0x0 / PUSH 0xd / PUSH EDI
    00568eba  MOV [ESI+0xb7],AX                 ; the name index
    00568ec1  MOV CX,word [EBX+0x8]             ; the type, the low word
    00568ec8  MOV [ESI+0xb9],CX                 ; the type
    00568ecf  CALL 0x625480                     ; unit_stat_value(merc, 0xd, 0)
    00568ed4  MOV EDX,[EBP-0x4]                 ; the saved row
    00568ed7  MOV [ESI+0xbb],EAX                ; the experience
    00568edd  MOV dword [ESI+0xaf],0x0          ; the flags, zeroed
    00568ee7  MOVZX EAX,word [EDX+0x114]        ; the row's NameFirst
    00568eee  SUB word [ESI+0xb7],AX            ; the name index less NameFirst
    00568ef5  MOV ECX,EDI
    00568ef7  CALL 0x5541b0                     ; the dead test
    00568efc  TEST EAX,EAX / JZ 0x568f0a
    00568f00  OR dword [ESI+0xaf],0x10000       ; the dead flag
    00568f0a  POP EDI / POP ESI / POP EBX / MOV ESP,EBP / POP EBP / RET 0x4

The five helpers are hooked as recorders, so what this claims is the function
itself: the two bail-outs (a null hireling and a null row, both before any
field write), the store widths (the seed and the experience as dwords, the
name index and the type as words out of dwords that may carry bits above the
word), the partial `MOV CX` at 0x568ec1 that carries the expansion's high
word under the class's low word into the stat 0xd call's ECX, the 16-bit wrap
of the name index less the row's NameFirst word at +0x114, the flags dword
zeroed before the dead test ORs 0x10000, the words
the calls push over the frame (the saved-row slot at [EBP-4] over the saved
ECX, the call return words at [E-0x18] and [E-0x24]), and the registers the
RET keeps per path.

The helpers and their conventions, from the disassembly of their entries and
the docs that cite them:

- `00574ec0`, the owner's hireling: collision.md:4498 "It calls
  `00574ec0(game, player, 7, 0)` (the constant 7 is the pet type; its name
  is a lead)" and merc-ai.md:164 "the owner's hireling (FUN_00574ec0, index
  7, flag 0)". Here the stack words are 7 then 1 and `RET 0x8` at 0x574f15.
- `00574bd0`, no names.tsv row and no doc cite found; called with ECX = the
  incoming EDX (the id) and EDX = [hireling+0xc], plain `RET` at 0x574c08.
  Its answer is dereferenced at +0 (seed), +0x4 (name index) and +0x8 (class
  dword) without a null test, so the cases keep it valid.
- `00625480`, unit_stat_value (names.tsv: "unit_stat_value(unit, stat id,
  layer 0)"); the two calls here carry stat 0xc and 0xd with layer 0, and
  `RET 0xc` as the oracles hooked before it.
- `006562f0`, the Hireling.txt row: collision.md:1653 "the mercenary's
  current-level Hireling.txt row (`FUN_006562f0`...)" and collision.md:4543
  "Row fields read: `+0x8` class, `+0x14` seller class, `+0x114` / `+0x116`
  first / last name word"; `RET 0xc` at 0x656303.
- `005541b0`, the dead test (combat.md:126 "the unit is dead
  (`FUN_005541b0`: a null unit, a player in...)", bugs.md:129 "the dead test
  is the mode"); plain `RET`, hooked with 0 stack words as before.

`XrefsTo 0x568e60` on 2026-12-17 lists one call site: 0x56928e in
`FUN_00568f20`, the save-header writer (d2s-header.md "Written"): the window
0x569283..0x56928e loads the header block address with `LEA EDX,[EBP-0x154]`,
pushes it, moves the client record into ECX (EDI) and the id into EDX (ESI).

56 planted bugs are checked: the hireling lookup (skipped, the stack words
swapped, the registers recorded wrong, the frame words it leaves), the two
bail-outs (fields written despite them, the residuals per path), the data
record call (skipped, the registers, the +0xc field read from +0x8), the
first stat call (skipped, the stat and layer swapped, the unit, ECX), the row
call (skipped, the expansion word, the class as a word, the stat answer,
ECX), the field stores (the seed read and stored at the wrong offset, the
name store as a byte, the type read from the name, the experience as a word,
the flags not zeroed, NameFirst read at +0x116, the subtraction skipped or
clamped instead of wrapped), the dead test (skipped, ECX, the OR skipped, the
mask, the test on the row), the residuals per path (EAX, ECX, EDX, EBX, ESI,
EDI, EBP), the frame and stack (the saved words, the return words of the row
and dead calls, ESP off by four, the edges below and above written, a write
past the header block).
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

FUNC = 0x568E60
NAME = "d2s_merc_fields"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec515356576a016a07"  # frame, the four pushes, PUSH 1, PUSH 7
                      "8b")                      # MOV EBX,EDX
TAIL_AT = FUNC + 0xAA                            # 0x568f0a
TAIL = bytes.fromhex("5f5e5b8be55dc20400")       # POP EDI/ESI/EBX, MOV ESP,EBP, POP EBP, RET 4
HIRELOOKUP = 0x574EC0                            # the owner's hireling, RET 8
DATA_GET = 0x574BD0                              # the data record, plain RET
STAT = 0x625480                                  # unit_stat_value, RET 0xc
ROWGET = 0x6562F0                                # the Hireling.txt row, RET 0xc
DEAD = 0x5541B0                                  # the dead test, plain RET
HIRE_RET = 0x568E74                              # what the hireling CALL leaves at [E-0x20]
ROW_RET = 0x568EA2                               # what the row CALL leaves at [E-0x24]
STAT2_RET = 0x568ED4                             # what the second stat CALL leaves at [E-0x24]
DEAD_RET = 0x568EFC                              # what the dead CALL leaves at [E-0x18]
REC = 0x24000000                                 # the player record
REC_SIZE = 0x74
REC_EXP = 0x70                                   # record+0x70, the expansion word
HIRE = 0x24010000                                # the hireling
HIRE_SIZE = 0x10
HIRE_FIELD = 0xC                                 # hireling+0xc, read into EDX
DATA = 0x24020000                                # the data record of FUN_00574bd0
DATA_SIZE = 0xC
DATA_SEED = 0x0                                  # data+0, the seed dword
DATA_NAME = 0x4                                  # data+4, the name index word
DATA_CLASS = 0x8                                 # data+8, the class dword
ROWB = 0x24030000                                # the Hireling.txt row
ROW_SIZE = 0x118                                 # dword-aligned with the edge
ROW_NAMEFIRST = 0x114                            # row+0x114, the NameFirst word
OUT = 0x24040000                                 # the header block
OUT_SIZE = 0xC0
OUT_FLAGS = 0xAF                                 # the flags dword
OUT_SEED = 0xB3                                  # the seed dword
OUT_NAME = 0xB7                                  # the name index word
OUT_TYPE = 0xB9                                  # the type word
OUT_EXP = 0xBB                                   # the experience dword
EDGE = 0x10                                      # the bytes read on either side
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                          # the return word over the one stack arg
ESP_AFTER_RET = ENTRY_ESP + 8                    # RET 4 pops the return word and the arg
WINDOW = 0x30                                    # the frame plus the residual call words
ABOVE = 0x10                                     # the caller side of the entry ESP
F_EBP = 0x2C                                     # the PUSH EBP, at the top of the window
F_ECX = 0x28                                     # [EBP-4]: the saved ECX, then the saved row
F_EBX = 0x24                                     # the pushed EBX
F_ESI = 0x20                                     # the pushed ESI
F_EDI = 0x1C                                     # the pushed EDI
F_18 = 0x18                                      # [E-0x18]: PUSH 1, then the call words
F_1C = 0x14                                      # [E-0x1c]: PUSH 7, then the call words
F_20 = 0x10                                      # [E-0x20]: the hireling CALL's return word
F_24 = 0x0C                                      # [E-0x24]: the row and stat CALLs' return words
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
BLOCKS = ((REC, REC_SIZE + EDGE), (HIRE, HIRE_SIZE + EDGE),
          (DATA, DATA_SIZE + EDGE), (ROWB, ROW_SIZE + EDGE),
          (OUT, OUT_SIZE + EDGE))
NAMES = ("rec", "hire", "data", "rowb", "out")
OBSERVABLES = NAMES + ("below", "above", "calls", "esp") + REGISTERS

MUTATIONS = ("hire_call_skipped", "hire_words_swapped", "hire_ecx_is_edx",
             "hire_edx_is_rec", "hire_frame_seed_word_lost",
             "hire_frame_ret_word_lost", "frame_a_word7_lost",
             "null_path_writes", "null_eax_kept", "null_ecx_zeroed",
             "null_edx_zeroed", "data_call_skipped", "data_ecx_is_rec",
             "data_edx_is_hire", "data_hire_field_is_8",
             "stat1_call_skipped", "stat1_stat_is_layer",
             "stat1_unit_is_data", "stat1_ecx_is_rec", "row_call_skipped",
             "row_word0_is_zero", "row_word1_is_word", "row_word2_is_zero",
             "row_ecx_is_zero", "row_null_still_writes", "row_null_eax_kept",
             "row_null_ecx_zeroed", "frame_b_seed_word_lost",
             "frame_c_ret_word_lost", "seed_offset_is_4",
             "seed_store_offset_is_b7", "name_store_is_byte",
             "type_offset_is_name", "exp_store_is_word", "flags_not_zeroed",
             "namefirst_offset_is_116", "name_sub_skipped",
             "name_sub_clamps_at_zero", "dead_call_skipped",
             "dead_ecx_is_zero", "dead_flag_or_skipped",
             "dead_flag_mask_is_0x20000", "dead_flag_from_row",
             "eax_residual_is_row", "ecx_residual_zeroed",
             "edx_residual_is_hire_field", "ebx_not_kept", "esi_not_kept",
             "edi_not_kept", "ebp_not_kept", "esp_off_by_four",
             "saved_ebp_word_lost", "below_edge_written",
             "out_written_past", "above_out_word_clobbered",
             "above_ret_word_lost")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def word(value):
    return struct.pack("<H", value & 0xFFFF)


class Mem:
    """The fake blocks as plain dwords, so the model and the rig agree."""

    def __init__(self, words):
        self.words = dict(words)

    def r32(self, address):
        return self.words.get(address, 0)

    def w32(self, address, value):
        self.words[address] = value & MASK

    def block(self, base, size):
        return b"".join(dword(self.r32(base + offset))
                        for offset in range(0, size, 4))


def incoming_of(seed):
    """The registers the entry sees: the record in ECX, the id in EDX."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": REC, "edx": 0x0000BEEF + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def image(case):
    """The dwords a case puts in the fake blocks."""
    words = {}
    for base, size in BLOCKS:
        block = pattern(size, (case["seed"] + base // 0x10000) & 0x7F)
        for offset in range(0, size, 4):
            words[base + offset] = int.from_bytes(block[offset:offset + 4], "little")
    words[REC + REC_EXP] = case["exp"]
    words[HIRE + HIRE_FIELD] = case["hire_field"]
    words[DATA + DATA_SEED] = case["data_seed"]
    words[DATA + DATA_NAME] = case["data_name"]
    words[DATA + DATA_CLASS] = case["data_class"]
    words[ROWB + ROW_NAMEFIRST] = case["namefirst"]
    return Mem(words)


def build(seed, exp, hire_ans, hire_field, data_seed, data_name, data_class,
          row_ans, namefirst, lvl, xp, dead):
    """One case: the record's expansion word, the hireling answer and its
    +0xc field, the data record's three fields, the row answer and its
    NameFirst word, the two stat answers and the dead answer."""
    case = {"seed": seed, "incoming": incoming_of(seed), "out": OUT,
            "exp": exp, "hire_ans": hire_ans, "hire_field": hire_field,
            "data_seed": data_seed, "data_name": data_name,
            "data_class": data_class, "row_ans": row_ans,
            "namefirst": namefirst, "dead": dead,
            "stats": {0xC: lvl, 0xD: xp}}
    case["mem"] = image(case)
    return case


SHAPES = (
    # (exp, hire_ans, hire_field, data_seed, data_name, data_class, row_ans,
    #  namefirst, lvl, xp, dead)
    # path A: no hireling, the two junk-register shapes
    (0x00001111, 0, 0x0000ABCD, 0x00000123, 0x0042, 0x00030007, ROWB,
     0x002A, 0x00000019, 0x000ABCDE, 0x40000000),
    (0x7FFFFFF0, 0, 0x12345678, 0x7FFFFFFF, 0x0101, 0x00020042, 0,
     0x0001, 1, 2, 3),
    # path B: a null row, the stat 0xc answer kept for the frame word
    (0x000000AB, HIRE, 0x00456789, 0x00000321, 0x0033, 0x00040008, 0,
     0x0010, 7, 0x00011111, 0),
    # path B with the expansion word large and the stat answer 0
    (0x7FFFFFFF, HIRE, 0x0F0F0F0F, 0x00000005, 0x0000, 0x00000001, 0,
     0x7F7F, 0, 0, 1),
    # path C, alive: the name above NameFirst, the class dword with a high word
    (0x00000002, HIRE, 0x00556789, 0x00000444, 0x0042, 0x00060009, ROWB,
     0x0020, 0x00000019, 0x000ABCDE, 0),
    # path C, dead: the dead flag ORs 0x10000
    (3, HIRE, 0x00667788, 0x00000321, 0x0055, 0x00070011, ROWB,
     0x0030, 0x20, 0x00022222, 1),
    # path C, the name below NameFirst: the word wraps
    (0, HIRE, 0x00778899, 0x00000006, 0x0005, 0x00010007, ROWB,
     0x000A, 5, 0x00033333, 0),
    # path C, the class dword with bits above the word: the row gets the dword
    (1, HIRE, 0x00889900, 0x00000007, 0x0009, 0x00020005, ROWB,
     0x0003, 9, 0x00044444, 1),
    # path C, the name index equal to NameFirst: the stored word is 0
    (2, HIRE, 0x0199AA01, 8, 0x002A, 0x0003000B, ROWB,
     0x002A, 11, 0x00055555, 0),
    # path C, the large values on both sides of the 0x80 byte boundary
    (0x7F7F7F7F, HIRE, 0x7F7F7F7F, 0x7F7F7F7F, 0x7F7F, 0x7F7F7F7F, ROWB,
     0x0001, 0x7F7F7F7F, 0x7F7F7F7F, 0x7FFFFFFF),
    # path C, the expansion word 1
    (1, HIRE, 0x00010002, 0x0000000A, 0x0064, 0x000100C8, ROWB,
     0x0063, 200, 0x00066666, 2),
    # path C, the dead answer large, the name below NameFirst
    (4, HIRE, 0x00030004, 0x0000000B, 0x00C8, 0x00020064, ROWB,
     0x00FF, 100, 0x00077777, 0x40000000),
    # path C, the name 0 against a large NameFirst
    (5, HIRE, 0x00050006, 0xC, 0x0000, 0x00030032, ROWB,
     0xFFFF, 50, 0x00088888, 0),
    # path B again, the stat 0xc answer 0 and the expansion large
    (0x55555555, HIRE, 0x00070008, 0xD, 0xE, 0x0009000F, 0,
     0x10, 0, 0x00099999, 0),
)


def fixed_cases():
    """The shapes enumerated before the random ones."""
    return tuple(build(index + 1, *shape) for index, shape in enumerate(SHAPES))


def make_case(rng, seed):
    """A shape drawn at random from the same safe family."""
    hire = rng.choice((0, HIRE))
    exp = rng.randrange(1 << 31)
    hire_field = rng.randrange(1 << 30)
    data_seed = rng.randrange(1 << 31)
    data_name = rng.randrange(1 << 15)
    data_class = (rng.randrange(1 << 16) << 16) | ((data_name + 1) & 0xFFFF)
    row = rng.choice((0, ROWB))
    namefirst = rng.randrange(0x8080)
    lvl = rng.randrange(1 << 30)
    xp = rng.randrange(1 << 31)
    dead = rng.choice((0, 1, 0x40000000, 0xE8))
    return build(seed, exp, hire, hire_field, data_seed, data_name,
                 data_class, row, namefirst, lvl, xp, dead)


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case only."""
    inc = case["incoming"]
    mem = image(case)
    hire = case["hire_ans"]
    row = case["row_ans"]
    exp = mem.r32(REC + REC_EXP)
    hire_field = mem.r32(HIRE + HIRE_FIELD)
    data_seed = mem.r32(DATA + DATA_SEED)
    data_name = mem.r32(DATA + DATA_NAME)
    data_class = mem.r32(DATA + DATA_CLASS)
    namefirst_at = (ROW_NAMEFIRST + 2 if mutation == "namefirst_offset_is_116"
                    else ROW_NAMEFIRST)
    namefirst = mem.r32(ROWB + namefirst_at)
    lvl = case["stats"].get(0xC, 0)
    xp = case["stats"].get(0xD, 0)
    dead = case["dead"]
    steps = []

    frame = bytearray(pattern(WINDOW, case["seed"]))
    frame[F_EBP:F_EBP + 4] = \
        dword(0 if mutation == "saved_ebp_word_lost" else inc["ebp"])
    frame[F_EBX:F_EBX + 4] = dword(inc["ebx"])
    frame[F_ESI:F_ESI + 4] = dword(inc["esi"])
    frame[F_EDI:F_EDI + 4] = dword(inc["edi"])
    if mutation == "below_edge_written":
        frame[0:4] = dword(MASK)

    def write_fields(target):
        """The field stores of the full path, in code order."""
        seed_at = OUT_NAME if mutation == "seed_store_offset_is_b7" else OUT_SEED
        seed_value = mem.r32(DATA + (DATA_NAME if mutation == "seed_offset_is_4"
                                     else DATA_SEED))
        target[seed_at:seed_at + 4] = dword(seed_value)
        if mutation == "name_store_is_byte":
            target[OUT_NAME] = data_name & 0xFF
        else:
            target[OUT_NAME:OUT_NAME + 2] = word(data_name)
        type_source = data_name if mutation == "type_offset_is_name" else data_class
        target[OUT_TYPE:OUT_TYPE + 2] = word(type_source)
        if mutation == "exp_store_is_word":
            target[OUT_EXP:OUT_EXP + 2] = word(xp)
        else:
            target[OUT_EXP:OUT_EXP + 4] = dword(xp)
        if mutation != "flags_not_zeroed":
            target[OUT_FLAGS:OUT_FLAGS + 4] = dword(0)
        if mutation != "name_sub_skipped":
            current = int.from_bytes(target[OUT_NAME:OUT_NAME + 2], "little")
            result = (current - namefirst) & 0xFFFF
            if mutation == "name_sub_clamps_at_zero" and current < namefirst:
                result = 0
            target[OUT_NAME:OUT_NAME + 2] = word(result)
        dead_set = dead != 0
        if mutation == "dead_flag_from_row":
            dead_set = row != 0
        if dead_set and mutation != "dead_flag_or_skipped":
            mask = 0x20000 if mutation == "dead_flag_mask_is_0x20000" else 0x10000
            flags = int.from_bytes(target[OUT_FLAGS:OUT_FLAGS + 4], "little")
            target[OUT_FLAGS:OUT_FLAGS + 4] = dword(flags | mask)

    if mutation != "hire_call_skipped":
        ecx = inc["edx"] if mutation == "hire_ecx_is_edx" else inc["ecx"]
        edx = inc["ecx"] if mutation == "hire_edx_is_rec" else inc["edx"]
        a0, a1 = (1, 7) if mutation == "hire_words_swapped" else (7, 1)
        steps.append(("hire", ecx, edx, a0, a1))

    if not hire:
        # path A: the null hireling, the epilogue, no field write
        frame[F_ECX:F_ECX + 4] = dword(inc["ecx"])
        frame[F_18:F_18 + 4] = \
            dword(0 if mutation == "hire_frame_seed_word_lost" else 1)
        frame[F_1C:F_1C + 4] = \
            dword(0 if mutation == "frame_a_word7_lost" else 7)
        frame[F_20:F_20 + 4] = \
            dword(0 if mutation == "hire_frame_ret_word_lost" else HIRE_RET)
        if mutation == "null_path_writes":
            target = bytearray(mem.block(OUT, OUT_SIZE + EDGE))
            write_fields(target)
            out_block = bytes(target)
        else:
            out_block = mem.block(OUT, OUT_SIZE + EDGE)
        eax = inc["eax"] if mutation == "null_eax_kept" else hire
        ecx = 0 if mutation == "null_ecx_zeroed" else inc["ecx"]
        edx = 0 if mutation == "null_edx_zeroed" else inc["edx"]
    else:
        # the data record call, 0x568e83
        if mutation != "data_call_skipped":
            ecx = inc["ecx"] if mutation == "data_ecx_is_rec" else inc["edx"]
            if mutation == "data_edx_is_hire":
                edx = hire
            elif mutation == "data_hire_field_is_8":
                edx = mem.r32(HIRE + 8)
            else:
                edx = hire_field
            steps.append(("data", ecx, edx))
        # the first unit_stat_value: the merc, stat 0xc, layer 0
        if mutation != "stat1_call_skipped":
            unit = DATA if mutation == "stat1_unit_is_data" else hire
            stat, layer = (0, 0xC) if mutation == "stat1_stat_is_layer" \
                else (0xC, 0)
            ecx = inc["ecx"] if mutation == "stat1_ecx_is_rec" else inc["edx"]
            steps.append(("stat", unit, stat, layer, ecx, hire_field))
        # the row call, 0x568e9d: the expansion, the class dword, the stat answer
        if mutation != "row_call_skipped":
            ecx = 0 if mutation == "row_ecx_is_zero" else exp
            a0 = 0 if mutation == "row_word0_is_zero" else exp
            a1 = (data_class & 0xFFFF) \
                if mutation == "row_word1_is_word" else data_class
            a2 = 0 if mutation == "row_word2_is_zero" else lvl
            steps.append(("row", ecx, hire_field, a0, a1, a2))
        frame[F_ECX:F_ECX + 4] = dword(row)
        if row == 0:
            # path B: the null row, the epilogue, no field write
            frame[F_18:F_18 + 4] = \
                dword(0 if mutation == "frame_b_seed_word_lost" else lvl)
            frame[F_1C:F_1C + 4] = dword(data_class)
            frame[F_20:F_20 + 4] = dword(exp)
            frame[F_24:F_24 + 4] = dword(ROW_RET)
            if mutation == "row_null_still_writes":
                target = bytearray(mem.block(OUT, OUT_SIZE + EDGE))
                write_fields(target)
                out_block = bytes(target)
            else:
                out_block = mem.block(OUT, OUT_SIZE + EDGE)
            eax = inc["eax"] if mutation == "row_null_eax_kept" else row
            ecx = 0 if mutation == "row_null_ecx_zeroed" else exp
            edx = hire_field
        else:
            # the second unit_stat_value: the merc, stat 0xd, layer 0.
            # 0x568ec1 writes CX only, so ECX carries the expansion's high
            # word under the class's low word into this call.
            ecx2 = (exp & 0xFFFF0000) | (data_class & 0xFFFF)
            steps.append(("stat", hire, 0xD, 0, ecx2, data_seed))
            # the dead test, 0x568ef7
            if mutation != "dead_call_skipped":
                ecx = 0 if mutation == "dead_ecx_is_zero" else hire
                steps.append(("dead", ecx, row))
            target = bytearray(mem.block(OUT, OUT_SIZE + EDGE))
            write_fields(target)
            out_block = bytes(target)
            frame[F_18:F_18 + 4] = dword(DEAD_RET)
            frame[F_1C:F_1C + 4] = dword(0xD)
            frame[F_20:F_20 + 4] = dword(hire)
            frame[F_24:F_24 + 4] = \
                dword(0 if mutation == "frame_c_ret_word_lost" else STAT2_RET)
            eax = row if mutation == "eax_residual_is_row" else dead
            ecx = 0 if mutation == "ecx_residual_zeroed" else hire
            edx = hire_field if mutation == "edx_residual_is_hire_field" else row

    ebx = DATA if mutation == "ebx_not_kept" else inc["ebx"]
    esi = 0 if mutation == "esi_not_kept" else inc["esi"]
    edi = 0 if mutation == "edi_not_kept" else inc["edi"]
    ebp = 0 if mutation == "ebp_not_kept" else inc["ebp"]

    above = bytearray(pattern(ABOVE, (case["seed"] + 1) & 0x7F))
    above[0:4] = dword(0 if mutation == "above_ret_word_lost" else emu.RET_MAGIC)
    above[4:8] = dword(0 if mutation == "above_out_word_clobbered" else case["out"])
    whole = {"below": bytes(frame), "above": bytes(above), "calls": steps,
             "esp": ENTRY_ESP + 4 if mutation == "esp_off_by_four"
             else ESP_AFTER_RET}
    for name, (base, size) in zip(NAMES, BLOCKS, strict=False):
        whole[name] = mem.block(base, size)
    whole["out"] = out_block
    if mutation == "out_written_past":
        whole["out"] = out_block[:OUT_SIZE] + dword(MASK) + out_block[OUT_SIZE + 4:]
    whole.update({"eax": eax & MASK, "ebx": ebx & MASK, "ecx": ecx & MASK,
                  "edx": edx & MASK, "esi": esi & MASK, "edi": edi & MASK,
                  "ebp": ebp & MASK})
    return whole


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
    """One emulator with the five helpers hooked; each case refills the fake
    blocks and the frame sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in ((STOCK_AT, STOCK, "head"), (TAIL_AT, TAIL, "tail")):
            if bytes(machine.read(at, len(stock))) != stock:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(stock)} "
                                 f"{what} bytes the oracle rebuilds")
        self.case = None
        self.seen = []
        machine.hook(HIRELOOKUP, self.hire_call, 2)
        machine.hook(DATA_GET, self.data_call, 0)
        machine.hook(STAT, self.stat_call, 3)
        machine.hook(ROWGET, self.row_call, 3)
        machine.hook(DEAD, self.dead_call, 0)

    def hire_call(self, h):
        """Take the lookup the entry builds: the record, the id, 7 and 1."""
        self.seen.append(("hire", h.mu.reg_read(UC_X86_REG_ECX),
                          h.mu.reg_read(UC_X86_REG_EDX), h.arg(0), h.arg(1)))
        return self.case["hire_ans"]

    def data_call(self, h):
        """Take the data record call: the id in ECX, [hireling+0xc] in EDX."""
        self.seen.append(("data", h.mu.reg_read(UC_X86_REG_ECX),
                          h.mu.reg_read(UC_X86_REG_EDX)))
        return DATA

    def stat_call(self, h):
        """Take a unit_stat_value call: the unit, the stat id, the layer."""
        self.seen.append(("stat", h.arg(0), h.arg(1), h.arg(2),
                          h.mu.reg_read(UC_X86_REG_ECX),
                          h.mu.reg_read(UC_X86_REG_EDX)))
        return self.case["stats"].get(h.arg(1), 0)

    def row_call(self, h):
        """Take the row call: the expansion, the class dword, the stat answer."""
        self.seen.append(("row", h.mu.reg_read(UC_X86_REG_ECX),
                          h.mu.reg_read(UC_X86_REG_EDX),
                          h.arg(0), h.arg(1), h.arg(2)))
        return self.case["row_ans"]

    def dead_call(self, h):
        """Take the dead test: the hireling in ECX."""
        self.seen.append(("dead", h.mu.reg_read(UC_X86_REG_ECX),
                          h.mu.reg_read(UC_X86_REG_EDX)))
        return self.case["dead"]

    def run(self, case):
        """A case dict: call the entry and read back what it left."""
        machine = self.machine
        mu = machine.mu
        self.case = case
        self.seen = []
        for base, size in BLOCKS:
            mu.mem_write(base, case["mem"].block(base, size))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, case["seed"]))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE, (case["seed"] + 1) & 0x7F))
        machine.call(FUNC, case["out"], limit=1_000_000,
                     regs=dict(case["incoming"]))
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
        got = rig.run(case)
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