# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_0045d3e0 of game.exe 1.14d, the own-player level-up side, against a
model transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python own_player_level_up.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0045d3e0

`FUN_0045d3e0` (197 bytes, 0x45d3e0..0x45d4a4) takes the unit in ECX (its
one caller `FUN_0045d4b0` at 0x45d502 passes ESI, the unit of the stat 12
packet row; bare `RET`, no stack word):

    0045d3e0  PUSH EBP / MOV EBP,ESP / SUB ESP,0xc / PUSH EBX / PUSH EDI
    0045d3e8  MOV EBX,ECX                       ; the unit
    0045d3ea  XOR EDI,EDI
    0045d3ec  CMP EBX,EDI / JZ 0x45d49f         ; a null unit: the epilogue
    0045d3f4  MOV EDX,[EBX+0x60]                ; the inventory
    0045d3f7  CMP EDX,EDI / JZ 0x45d49f         ; a null inventory
    0045d3ff  MOV ECX,[EBX+0xa8]                ; the skill list header
    0045d405  MOV EAX,[ECX+0x8]                 ; the left selection
    0045d408  CMP EAX,EDI / JZ 0x45d416
    0045d40c  MOV EAX,[EAX]                     ; its record
    0045d40e  MOVSX EAX,word ptr [EAX]          ; the id word
    0045d411  MOV [EBP-0x8],EAX                 ; local1
    0045d416  MOV [EBP-0x8],EDI                 ; or 0
    0045d419  MOV ECX,[ECX+0xc]                 ; the right selection
    0045d41c  CMP ECX,EDI / JZ 0x45d42a
    0045d420  MOV ECX,[ECX] / MOVSX EAX,word[ECX]
    0045d425  MOV [EBP-0xc],EAX                 ; local2
    0045d42a  MOV [EBP-0xc],EDI                 ; or 0
    0045d42d  PUSH ESI / PUSH EDX
    0045d42f  CALL 0x0063b2c0                   ; inv_first(inventory)
    0045d434  MOV ESI,EAX
    0045d436  CMP ESI,EDI / JZ 0x45d486         ; an empty list: the tail
    0045d440  PUSH ESI                          ; LOOP:
    0045d441  CALL 0x0063dfa0                   ; inv_next(node)
    0045d446  PUSH ESI
    0045d447  MOV EDI,EAX                       ; the next node
    0045d449  CALL 0x0063dfd0                   ; inv_item(node)
    0045d44e  MOV ESI,EAX                       ; the item
    0045d450  TEST ESI,ESI
    0045d452  MOV [EBP-0x4],0x0                 ; local3 = 0, every round
    0045d459  JZ 0x45d480
    0045d45b  CMP dword ptr [ESI],0x4           ; the item type
    0045d45e  JNZ 0x45d480
    0045d460  LEA ECX,[EBP-0x4]
    0045d463  PUSH ECX / PUSH ESI
    0045d465  CALL 0x00625820                   ; the owner lookup, out local3
    0045d46a  TEST EAX,EAX / JZ 0x45d480
    0045d46e  PUSH ESI / PUSH EBX
    0045d470  CALL 0x006277f0                   ; detach(unit, item)
    0045d475  MOV EDX,[EBP-0x4]                 ; the layer the lookup wrote
    0045d478  PUSH EDX / PUSH ESI / PUSH EBX
    0045d47b  CALL 0x00627910                   ; reattach(unit, item, layer)
    0045d480  TEST EDI,EDI
    0045d482  MOV ESI,EDI
    0045d484  JNZ 0x45d440                      ; on to the next node
    0045d486  MOV EAX,[EBP-0x8]                 ; TAIL:
    0045d489  PUSH -0x1 / PUSH EAX / PUSH EBX
    0045d48d  CALL 0x00643bc0                   ; the left skill set
    0045d492  MOV ECX,[EBP-0xc]
    0045d495  PUSH -0x1 / PUSH ECX / PUSH EBX
    0045d499  CALL 0x00643c50                   ; the right skill set
    0045d49e  POP ESI
    0045d49f  POP EDI / POP EBX / MOV ESP,EBP / POP EBP / RET

The eight helpers are hooked as recorders (the stub writes only EAX, ESP
and the return word, so the other registers and the whole frame survive):
the inventory walk trio `FUN_0063b2c0` / `FUN_0063dfa0` / `FUN_0063dfd0`
(player-frontier.md: the entry that holds an item), the owner lookup
`FUN_00625820` (npc-menu.md: finds the attached stat list and its layer,
written through the out pointer only when the answer is non-zero), the
detach / reattach pair `FUN_006277f0` / `FUN_00627910` (npc-menu.md: the
merc stat list move) and the two selected-skill setters `FUN_00643bc0` /
`FUN_00643c50` (skills.md: the list header's +8 / +0xc selections). What
this claims is the function itself: the two null gates, the two sign
extended id words read through the header selections, the walk over the
inventory, the type 4 gate on each item, the local3 reset every round, the
owner answer gating the detach / reattach pair, the layer word the
reattach carries, the two tail calls with their -1 levels, the frame words
the calls leave and the registers the RET keeps per path.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x45D3E0
NAME = "own_player_level_up"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec83ec0c5357")          # frame + PUSH EBX/EDI
UNIT_GATE_AT = FUNC + 0xC                          # 0x45d3ec
UNIT_GATE = bytes.fromhex("3bdf0f84ab000000")      # CMP EBX,EDI; JZ
INV_GATE_AT = FUNC + 0x17                          # 0x45d3f7
INV_GATE = bytes.fromhex("3bd70f84a0000000")       # CMP EDX,EDI; JZ
TAIL_AT = FUNC + 0xBE                              # 0x45d49e
TAIL = bytes.fromhex("5e5f5b8be55dc3")             # POP ESI/EDI/EBX, RET
FIRST = 0x63B2C0           # inv_first(inventory), one stack word
NEXT = 0x63DFA0            # inv_next(node), one stack word
ITEM = 0x63DFD0            # inv_item(node), one stack word
OWNER = 0x625820           # the owner lookup(item, out), two stack words
DETACH = 0x6277F0          # detach(unit, item), two stack words
REATTACH = 0x627910        # reattach(unit, item, layer), three stack words
LEFT = 0x643BC0            # the left skill set(unit, skill, level)
RIGHT = 0x643C50           # the right skill set(unit, skill, level)
TYPE = 4                   # CMP dword ptr [ESI],0x4
FIRST_RET = FUNC + 0x54    # the word CALL 0x63b2c0 leaves, 0x45d434
NEXT_RET = FUNC + 0x46     # the word CALL 0x63dfa0 leaves, 0x45d446
ITEM_RET = FUNC + 0x4E     # the word CALL 0x63dfd0 leaves, 0x45d44e
OWNER_RET = FUNC + 0x6A    # the word CALL 0x625820 leaves, 0x45d46a
DETACH_RET = FUNC + 0x75   # the word CALL 0x6277f0 leaves, 0x45d475
REATTACH_RET = FUNC + 0x80  # the word CALL 0x627910 leaves, 0x45d480
LEFT_RET = FUNC + 0xB2     # the word CALL 0x643bc0 leaves, 0x45d492
RIGHT_RET = FUNC + 0xBE    # the word CALL 0x643c50 leaves, 0x45d49e
UNIT = 0x24100000          # the fake unit
UNIT_SIZE = 0xB0
UNIT_INV = 0x60            # the inventory value of the unit
UNIT_HEADER = 0xA8         # the skill list header of the unit
HEADER = 0x24120000        # the fake skill list header
HEADER_SIZE = 0x18
HEADER_LEFT = 8            # the left selection pointer
HEADER_RIGHT = 0xC         # the right selection pointer
SEL_L = 0x24130000         # the fake left selection node
SEL_R = 0x24140000         # the fake right selection node
SEL_SIZE = 0x10
REC_L = 0x24150000         # the fake left record
REC_R = 0x24160000         # the fake right record
REC_SIZE = 0x10
NODE1 = 0x24170000         # the fake inventory nodes, never dereferenced
NODE2 = 0x24180000
NODE3 = 0x24190000
NODE_SIZE = 0x10
ITEM1 = 0x241A0000         # the fake items, +0 the type dword
ITEM2 = 0x241B0000
ITEM3 = 0x241C0000
ITEM_SIZE = 0x20
INV = 0x24200000           # the inventory value, passed but not read
INV_SIZE = 0x20
EDGE = 0x10                # the bytes read on either side
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                      # the return word, no stack arg
ESP_AFTER_RET = ENTRY_ESP + 4                # RET pops the return word
LOCAL3 = ENTRY_ESP - 8                       # [EBP-0x4]
WINDOW = 0x30                                # the frame below the entry ESP
ABOVE = 8                                    # the caller side of the entry ESP
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
BLOCKS = ((UNIT, UNIT_SIZE + EDGE), (HEADER, HEADER_SIZE + EDGE),
          (SEL_L, SEL_SIZE + EDGE), (SEL_R, SEL_SIZE + EDGE),
          (REC_L, REC_SIZE + EDGE), (REC_R, REC_SIZE + EDGE),
          (NODE1, NODE_SIZE + EDGE), (NODE2, NODE_SIZE + EDGE),
          (NODE3, NODE_SIZE + EDGE), (ITEM1, ITEM_SIZE + EDGE),
          (ITEM2, ITEM_SIZE + EDGE), (ITEM3, ITEM_SIZE + EDGE),
          (INV, INV_SIZE + EDGE))
NAMES = ("unitb", "headerb", "sel_lb", "sel_rb", "rec_lb", "rec_rb",
         "node1b", "node2b", "node3b", "item1b", "item2b", "item3b",
         "invb")
OBSERVABLES = NAMES + ("below", "above", "calls", "esp") + REGISTERS

MUTATIONS = ("null_unit_gate_ignored", "null_inv_gate_ignored",
             "head_zero_gate_ignored", "type_gate_ignored",
             "type_offset_is_8", "type_value_is_5",
             "loop_stops_at_first", "loop_extra_iteration",
             "next_item_swapped", "local3_reset_skipped",
             "local3_reset_is_ff", "local1_store_skipped",
             "local2_store_skipped", "local1_deref_once",
             "local2_deref_once", "local1_sign_is_zero",
             "local2_sign_is_zero", "local1_from_right",
             "esi_save_slot_is_head", "saved_esi_word_lost",
             "saved_ebp_word_lost", "saved_ebx_word_lost",
             "saved_edi_word_lost",
             "owner_call_skipped", "owner_args_swapped",
             "owner_out_offset_is_4", "detach_call_skipped",
             "detach_args_swapped", "reattach_call_skipped",
             "reattach_args_order", "reattach_layer_is_zero",
             "left_call_skipped", "right_call_skipped",
             "tail_order_swapped", "left_skill_is_local2",
             "left_level_is_zero", "right_skill_is_local1",
             "right_level_is_zero", "right_skill_word_lost",
             "right_ret_word_lost", "eax_residual_zeroed",
             "ecx_residual_is_unit", "edx_residual_zeroed",
             "edx_residual_is_inv", "esi_not_kept", "edi_not_kept",
             "ebx_not_kept", "ebp_not_kept", "esp_off_by_four",
             "below_edge_written", "above_ret_word_lost",
             "unit_block_written_past", "item_block_written_past",
             "header_block_written_past")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def sign16(word):
    """MOVSX of a word: the value as a signed 32-bit dword."""
    return word - 0x10000 if word >= 0x8000 else word


class Mem:
    """The fake blocks as plain dwords."""

    def __init__(self, words):
        self.words = dict(words)

    def r32(self, address):
        return self.words.get(address, 0)

    def w32(self, address, value):
        self.words[address] = value & MASK

    def r16(self, address):
        """The word at `address`, which may straddle a dword boundary."""
        lo = self.r32(address & ~3)
        off = address & 3
        if off == 3:
            return (lo >> 24) | ((self.r32(address + 1) & 0xFF) << 8)
        return (lo >> (8 * off)) & 0xFFFF

    def block(self, base, size):
        return b"".join(dword(self.r32(base + offset))
                        for offset in range(0, size, 4))


def set_word16(mem, address, value):
    """The word `value` at `address`, the other bytes of the dwords kept."""
    at = address & ~3
    off = address & 3
    block = bytearray(dword(mem.r32(at)))
    block[off] = value & 0xFF
    if off < 3:
        block[off + 1] = (value >> 8) & 0xFF
        mem.w32(at, int.from_bytes(block, "little"))
    else:
        mem.w32(at, int.from_bytes(block, "little"))
        nxt = bytearray(dword(mem.r32(at + 4)))
        nxt[0] = (value >> 8) & 0xFF
        mem.w32(at + 4, int.from_bytes(nxt, "little"))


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


def incoming_of(seed, unit):
    """The registers the entry sees: the unit in ECX and non-zero values for
    the rest (EBX, ESI, EDI and EBP come back as they went in; EAX and the
    frame expose what the paths leave)."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": unit, "edx": 0x50000000 + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def image(case):
    """The dwords a case puts in the fake blocks."""
    words = {}
    for base, size in BLOCKS:
        block = pattern(size, (case["seed"] + base // 0x10000) & 0x7F)
        for offset in range(0, size, 4):
            words[base + offset] = int.from_bytes(block[offset:offset + 4],
                                                 "little")
    mem = Mem(words)
    if case["unit"]:
        mem.w32(UNIT + UNIT_INV, case["inv"])
        mem.w32(UNIT + UNIT_HEADER, HEADER)
    sel_l, rec_l, id_l, sel_r, rec_r, id_r = case["sels"]
    mem.w32(HEADER + HEADER_LEFT, sel_l)      # the null gate must see 0
    mem.w32(HEADER + HEADER_RIGHT, sel_r)
    if sel_l:
        mem.w32(sel_l, rec_l)
        set_word16(mem, rec_l, id_l)
    if sel_r:
        mem.w32(sel_r, rec_r)
        set_word16(mem, rec_r, id_r)
    for item, typ in zip(case["items"], case["types"], strict=False):
        if item:
            mem.w32(item, typ)
    return mem


def build(seed, unit, inv, sels, firsts, nexts, items, types, owner_ans,
          owner_out, left_ret, right_ret):
    """One case: the unit, its inventory value, the two selection chains
    (selection pointer, record pointer, id word), the walk answers (the
    list head, the next nodes, the items and their type dwords), the owner
    answers (one per type 4 item, the out word only when the answer is
    non-zero) and the two tail answers."""
    case = {"seed": seed, "incoming": incoming_of(seed, unit),
            "unit": unit, "inv": inv, "sels": tuple(sels),
            "firsts": list(firsts), "nexts": list(nexts),
            "items": list(items), "types": list(types),
            "owner_ans": list(owner_ans), "owner_out": list(owner_out),
            "left_ret": left_ret, "right_ret": right_ret}
    case["mem"] = image(case)
    return case


DEFAULT_SELS = (SEL_L, REC_L, 0x0012, SEL_R, REC_R, 0x0034)

SHAPES = (
    # (unit, inv, sels, firsts, nexts, items, types, owner_ans, owner_out,
    #  left_ret, right_ret)
    # 1: the null unit
    (0, INV, DEFAULT_SELS, [NODE1], [], [], [], [], [], 0x111, 0x222),
    # 2: the null inventory
    (UNIT, 0, DEFAULT_SELS, [NODE1], [], [], [], [], [], 0x111, 0x222),
    # 3: the empty list, the tail still runs
    (UNIT, INV, DEFAULT_SELS, [0], [], [], [], [], [], 0x333, 0x444),
    # 4: one round, the entry holds no item
    (UNIT, INV, DEFAULT_SELS, [NODE1], [0], [0], [], [], [], 0x111, 0x222),
    # 5: one round, the item is not type 4
    (UNIT, INV, DEFAULT_SELS, [NODE1], [0], [ITEM1], [5], [], [],
     0x111, 0x222),
    # 6: type 4 but the owner lookup answers 0
    (UNIT, INV, DEFAULT_SELS, [NODE1], [0], [ITEM1], [4], [0], [],
     0x111, 0x222),
    # 7: the full detach / reattach round
    (UNIT, INV, DEFAULT_SELS, [NODE1], [0], [ITEM1], [4], [1],
     [0x0A0B0C01], 0x333, 0x444),
    # 8: two rounds, the second holds no item
    (UNIT, INV, DEFAULT_SELS, [NODE1], [NODE2, 0], [ITEM1, 0], [4, 0],
     [1], [0x11223344], 0x111, 0x222),
    # 9: three rounds, the middle item is not type 4
    (UNIT, INV, DEFAULT_SELS, [NODE1], [NODE2, NODE3, 0],
     [ITEM1, ITEM2, ITEM3], [4, 7, 4], [1, 1], [0x55, 0x66], 0x333, 0x444),
    # 10: both id words negative once sign extended
    (UNIT, INV, (SEL_L, REC_L, 0xFF80, SEL_R, REC_R, 0x8001),
     [NODE1], [0], [ITEM1], [4], [1], [0x77], 0x111, 0x222),
    # 11: the left selection is null
    (UNIT, INV, (0, 0, 0, SEL_R, REC_R, 0x0099),
     [NODE1], [0], [ITEM1], [4], [1], [0x88], 0x111, 0x222),
    # 12: the left record read straddles a dword boundary
    (UNIT, INV, (SEL_L, REC_L + 3, 0x7FFF, SEL_R, REC_R, 0x0034),
     [NODE1], [0], [ITEM1], [4], [1], [0x99], 0x111, 0x222),
    # 13: the left record read at offset 2
    (UNIT, INV, (SEL_L, REC_L + 2, 0xABCD, SEL_R, REC_R, 0x0034),
     [NODE1], [0], [ITEM1], [4], [1], [0xAA], 0x111, 0x222),
    # 14: the id word 0xFFFF and large tail answers
    (UNIT, INV, (SEL_L, REC_L, 0xFFFF, SEL_R, REC_R, 0x0034),
     [NODE1], [0], [ITEM1], [4], [1], [0xBB], 0x7F7F7F7F, 0x7F7F7F00),
    # 15: the inventory is a value the blocks do not back, empty list
    (UNIT, 0x12345678, DEFAULT_SELS, [0], [], [], [], [], [], 0x111, 0x222),
    # 16: the right selection is null
    (UNIT, INV, (SEL_L, REC_L, 0x0012, 0, 0, 0),
     [NODE1], [0], [ITEM1], [4], [1], [0xCC], 0x111, 0x222),
)


def fixed_cases():
    """The shapes enumerated before the random ones."""
    return tuple(build(index + 1, *shape)
                 for index, shape in enumerate(SHAPES))


def make_case(rng, seed):
    """A shape drawn at random from the same safe family."""
    scenario = rng.randrange(8)
    left_ret = rng.randrange(1 << 24) | 0x00100000
    right_ret = rng.randrange(1 << 24) | 0x00200000
    id_l = rng.randrange(1 << 16)
    id_r = rng.randrange(1 << 16)
    if scenario == 0:                       # a null unit or inventory
        if rng.randrange(2):
            return build(seed, 0, INV, DEFAULT_SELS, [NODE1], [], [],
                         [], [], [], left_ret, right_ret)
        return build(seed, UNIT, 0, DEFAULT_SELS, [NODE1], [], [],
                     [], [], [], left_ret, right_ret)
    if scenario == 1:                       # the empty list
        return build(seed, UNIT, INV, DEFAULT_SELS, [0], [], [],
                     [], [], [], left_ret, right_ret)
    sel_l = rng.choice((SEL_L, SEL_L, SEL_L, 0))
    sel_r = rng.choice((SEL_R, SEL_R, SEL_R, 0))
    rec_l = REC_L + rng.choice((0, 2, 3))
    rec_r = REC_R + rng.choice((0, 2, 3))
    sels = (sel_l, rec_l, id_l, sel_r, rec_r, id_r)
    if scenario == 2:                       # one round, no item
        return build(seed, UNIT, INV, sels, [NODE1], [0], [0],
                     [], [], [], left_ret, right_ret)
    if scenario == 3:                       # the item is not type 4
        typ = rng.randrange(1 << 8)
        while typ == 4:
            typ = rng.randrange(1 << 8)
        return build(seed, UNIT, INV, sels, [NODE1], [0], [ITEM1],
                     [typ], [], [], left_ret, right_ret)
    if scenario == 4:                       # type 4, owner answers 0
        return build(seed, UNIT, INV, sels, [NODE1], [0], [ITEM1],
                     [4], [0], [], left_ret, right_ret)
    if scenario == 5:                       # the full round
        return build(seed, UNIT, INV, sels, [NODE1], [0], [ITEM1],
                     [4], [1], [rng.randrange(1 << 24)], left_ret,
                     right_ret)
    if scenario == 6:                       # two or three rounds
        rounds = rng.randrange(2, 4)
        nexts = [NODE1 + 0x10000 * i for i in range(1, rounds)] + [0]
        items = [ITEM1 + 0x10000 * i for i in range(rounds)]
        types = [4 if rng.randrange(2) else rng.randrange(1 << 8) | 8
                 for _ in range(rounds)]
        ans = [1 if typ == 4 and rng.randrange(4) else 0 for typ in types]
        out = [rng.randrange(1 << 24) for a in ans if a]
        return build(seed, UNIT, INV, sels, [NODE1], nexts, items,
                     types, ans, out, left_ret, right_ret)
    # scenario 7: a processing round with wild id words
    return build(seed, UNIT, INV, sels, [NODE1], [0], [ITEM1],
                 [4], [1], [rng.randrange(1 << 24)], left_ret, right_ret)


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

    firsts = Script(case["firsts"])
    nexts = Script(case["nexts"])
    items = Script(case["items"])
    owner_ans = Script(case["owner_ans"])
    owner_out = Script(case["owner_out"])

    def finish(eax, ecx, edx):
        """The observables a path leaves: the epilogue has run (RET popped
        the return word), the registers as the RET keeps them."""
        whole = {"below": bytes(frame), "above": bytes(above), "calls": steps,
                 "esp": ESP_AFTER_RET + 4 if mutation == "esp_off_by_four"
                 else ESP_AFTER_RET}
        for name, (base, size) in zip(NAMES, BLOCKS, strict=False):
            whole[name] = mem.block(base, size)
        if mutation == "unit_block_written_past":
            block = bytearray(mem.block(UNIT, UNIT_SIZE + EDGE))
            block[UNIT_SIZE:UNIT_SIZE + 4] = dword(MASK)
            whole["unitb"] = bytes(block)
        if mutation == "item_block_written_past":
            block = bytearray(mem.block(ITEM1, ITEM_SIZE + EDGE))
            block[ITEM_SIZE:ITEM_SIZE + 4] = dword(MASK)
            whole["item1b"] = bytes(block)
        if mutation == "header_block_written_past":
            block = bytearray(mem.block(HEADER, HEADER_SIZE + EDGE))
            block[HEADER_SIZE:HEADER_SIZE + 4] = dword(MASK)
            whole["headerb"] = bytes(block)
        whole.update({"eax": 0 if mutation == "eax_residual_zeroed"
                      else eax & MASK,
                      "ebx": 0 if mutation == "ebx_not_kept"
                      else inc["ebx"] & MASK,
                      "ecx": (case["unit"] if mutation == "ecx_residual_is_unit"
                              else ecx) & MASK,
                      "edx": 0 if mutation == "edx_residual_zeroed"
                      else edx & MASK,
                      "esi": 0 if mutation == "esi_not_kept"
                      else inc["esi"] & MASK,
                      "edi": 0 if mutation == "edi_not_kept"
                      else inc["edi"] & MASK,
                      "ebp": 0 if mutation == "ebp_not_kept"
                      else inc["ebp"] & MASK})
        if mutation == "edx_residual_is_inv":
            whole["edx"] = inv & MASK
        return whole

    # PUSH EBP; the frame base, then the two prologue saves
    fw(-4, 0 if mutation == "saved_ebp_word_lost" else inc["ebp"])
    fw(-0x14, 0 if mutation == "saved_ebx_word_lost" else inc["ebx"])
    fw(-0x18, 0 if mutation == "saved_edi_word_lost" else inc["edi"])
    unit = case["unit"]
    inv = 0
    if unit == 0 and mutation != "null_unit_gate_ignored":
        # EDX still the incoming value; ESI never pushed
        return finish(inc["eax"], 0, inc["edx"])
    inv = mem.r32(unit + UNIT_INV)
    if inv == 0 and mutation != "null_inv_gate_ignored":
        return finish(inc["eax"], unit, 0)
    # the two selected-skill id words, read through the header selections
    header = mem.r32(unit + UNIT_HEADER)
    sel_l = mem.r32(header + HEADER_LEFT)
    sel_r = mem.r32(header + HEADER_RIGHT)
    l1 = 0
    if sel_l:
        src = mem.r32(sel_r) if mutation == "local1_from_right" and sel_r \
            else mem.r32(sel_l)
        if mutation == "local1_deref_once":
            src = sel_l
        word = mem.r16(src)
        l1 = word & 0xFFFF if mutation == "local1_sign_is_zero" \
            else sign16(word)
    l2 = 0
    if sel_r:
        rec = mem.r32(sel_r)
        if mutation == "local2_deref_once":
            rec = sel_r
        word = mem.r16(rec)
        l2 = word & 0xFFFF if mutation == "local2_sign_is_zero" \
            else sign16(word)
    if mutation != "local1_store_skipped":
        fw(-0xC, l1)
    if mutation != "local2_store_skipped":
        fw(-0x10, l2)
    # inv_first(inventory), 0x45d42f; the saved ESI word of the full path
    steps.append(("first", inv))
    head = firsts.take()
    if mutation == "head_zero_gate_ignored" and head == 0:
        head = NODE1
    if mutation == "saved_esi_word_lost":
        fw(-0x1C, 0)
    elif mutation == "esi_save_slot_is_head":
        fw(-0x1C, head)
    else:
        fw(-0x1C, inc["esi"])
    # the walk, 0x45d440..0x45d484
    edx_now = inv
    node = head
    extra = mutation == "loop_extra_iteration"
    did_extra = False
    rounds = 0
    while head != 0:                     # the empty-list gate at 0x45d436
        rounds += 1
        if rounds > 64:
            break
        steps.append(("next", node))
        steps.append(("item", node))
        if mutation == "next_item_swapped":
            nxt = items.take()
            itm = nexts.take()
        else:
            nxt = nexts.take()
            itm = items.take()
        if mutation != "local3_reset_skipped":
            fw(-8, MASK if mutation == "local3_reset_is_ff" else 0)
        if itm:
            at = itm + 8 if mutation == "type_offset_is_8" else itm
            want = 5 if mutation == "type_value_is_5" else TYPE
            if mutation == "type_gate_ignored" or mem.r32(at) == want:
                out_at = ENTRY_ESP - 4 if mutation == "owner_out_offset_is_4" \
                    else LOCAL3
                if mutation != "owner_call_skipped":
                    if mutation == "owner_args_swapped":
                        steps.append(("owner", out_at, itm))
                    else:
                        steps.append(("owner", itm, out_at))
                ans = owner_ans.take()
                out = owner_out.take() if ans else 0
                if ans:
                    layer = 0 if mutation == "reattach_layer_is_zero" else out
                    edx_now = layer
                    if mutation != "detach_call_skipped":
                        steps.append(("detach", itm, unit)
                                     if mutation == "detach_args_swapped"
                                     else ("detach", unit, itm))
                    if mutation != "reattach_call_skipped":
                        steps.append(("reattach", unit, layer, itm)
                                     if mutation == "reattach_args_order"
                                     else ("reattach", unit, itm, layer))
                    if mutation != "owner_call_skipped":
                        fw(-4 if mutation == "owner_out_offset_is_4" else -8,
                           out)
        node = nxt
        if nxt != 0:
            if mutation == "loop_stops_at_first":
                break
            continue
        if extra and not did_extra:
            did_extra = True
            continue
        break
    # the two selected-skill calls of the tail, 0x45d486..0x45d499
    l1_arg = l2 if mutation == "left_skill_is_local2" else l1
    l2_arg = l1 if mutation == "right_skill_is_local1" else l2
    left_lvl = 0 if mutation == "left_level_is_zero" else MASK
    right_lvl = 0 if mutation == "right_level_is_zero" else MASK
    if mutation != "left_call_skipped":
        steps.append(("left", unit, l1_arg & MASK, left_lvl & MASK))
    if mutation != "right_call_skipped":
        steps.append(("right", unit, l2_arg & MASK, right_lvl & MASK))
    if mutation == "tail_order_swapped" and len(steps) >= 2 \
            and steps[-1][0] == "right" and steps[-2][0] == "left":
        steps[-2:] = [steps[-1], steps[-2]]
    # the scratch words the two tail calls leave; the right call is the
    # last writer of the four slots
    if mutation != "left_call_skipped":
        fw(-0x20, MASK)
        fw(-0x24, l1_arg)
        fw(-0x28, unit)
        fw(-0x2C, LEFT_RET)
    if mutation != "right_call_skipped":
        fw(-0x20, MASK)
        if mutation != "right_skill_word_lost":
            fw(-0x24, l2_arg)
        fw(-0x28, unit)
        if mutation != "right_ret_word_lost":
            fw(-0x2C, RIGHT_RET)
    return finish(case["right_ret"], l2, edx_now)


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
    """One emulator with the eight helpers hooked; each case refills the
    fake blocks and the frame sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in ((STOCK_AT, STOCK, "head"),
                                (UNIT_GATE_AT, UNIT_GATE, "unit gate"),
                                (INV_GATE_AT, INV_GATE, "inventory gate"),
                                (TAIL_AT, TAIL, "tail")):
            if bytes(machine.read(at, len(stock))) != stock:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(stock)} "
                                 f"{what} bytes the oracle rebuilds")
        self.case = None
        self.seen = []
        machine.hook(FIRST, self.first_call, 1)
        machine.hook(NEXT, self.next_call, 1)
        machine.hook(ITEM, self.item_call, 1)
        machine.hook(OWNER, self.owner_call, 2)
        machine.hook(DETACH, self.detach_call, 2)
        machine.hook(REATTACH, self.reattach_call, 3)
        machine.hook(LEFT, self.left_call, 3)
        machine.hook(RIGHT, self.right_call, 3)

    # ---- the hooks ----------------------------------------------------
    def first_call(self, h):
        """Take inv_first: the inventory word."""
        self.seen.append(("first", h.arg(0)))
        return self.firsts.take()

    def next_call(self, h):
        """Take inv_next: the node."""
        self.seen.append(("next", h.arg(0)))
        return self.nexts.take()

    def item_call(self, h):
        """Take inv_item: the node, the answer the item or 0."""
        self.seen.append(("item", h.arg(0)))
        return self.items.take()

    def owner_call(self, h):
        """Take the owner lookup: the item and the out pointer; the out
        word only when the answer is non-zero."""
        item, out_at = h.arg(0), h.arg(1)
        self.seen.append(("owner", item, out_at))
        ans = self.owner_ans.take()
        if ans:
            out = self.owner_out.take()
            self.machine.w32(out_at, out)
            return ans
        return 0

    def detach_call(self, h):
        """Take detach: the unit and the item."""
        self.seen.append(("detach", h.arg(0), h.arg(1)))
        return 0

    def reattach_call(self, h):
        """Take reattach: the unit, the item and the layer."""
        self.seen.append(("reattach", h.arg(0), h.arg(1), h.arg(2)))
        return 0

    def left_call(self, h):
        """Take the left skill set: the unit, the id and the level."""
        self.seen.append(("left", h.arg(0), h.arg(1), h.arg(2)))
        return self.case["left_ret"]

    def right_call(self, h):
        """Take the right skill set: the unit, the id and the level."""
        self.seen.append(("right", h.arg(0), h.arg(1), h.arg(2)))
        return self.case["right_ret"]

    # ---- one case -----------------------------------------------------
    def run(self, case):
        """A case dict: call the entry and read back what it left."""
        machine = self.machine
        mu = machine.mu
        self.case = case
        self.seen = []
        self.firsts = Script(case["firsts"], strict=True, label="firsts")
        self.nexts = Script(case["nexts"], strict=True, label="nexts")
        self.items = Script(case["items"], strict=True, label="items")
        self.owner_ans = Script(case["owner_ans"], strict=True, label="owner_ans")
        self.owner_out = Script(case["owner_out"], strict=True, label="owner_out")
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
    parser.add_argument("--seed", type=int, default=20261218)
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