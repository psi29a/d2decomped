# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_00543140 of game.exe 1.14d, the inactive unit remove, against a
model transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python inactive_unit_remove.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00543140

`FUN_00543140` (175 bytes, 0x543140..0x5431ee) takes the game in `ECX`, the
unit type word in `DX` and two stack words, the class id and the act:

    00543148  MOV DI,DX                       ; the type word
    0054314b  CMP DI,1 / JNZ 0x54316d         ; type 1 splits the two paths
    0054314f  MOV word ptr [EBP-4],DI         ; the saved type word
    00543153  MOV dword ptr [EBP-8],ECX       ; the saved game
  type 1 (0x543158): the monster-record drop, delegated
    00543158  MOV AL,[EBP+0xc]                ; the act byte
    0054315b  MOV EBX,[EBP+8]                 ; the class id
    0054315e  MOV EDI,ECX                     ; the game
    00543160  CALL 0x541c50                   ; AL act, EDI game, BX class
    00543165  POP EDI / POP EBX / MOV ESP,EBP / POP EBP / RET 8
  type != 1 (0x54316d): the unit-record scan
    0054316d  MOVZX EAX,[EBP+0xc]             ; the act byte
    00543171  PUSH ESI
    00543172  MOV ESI,[ECX+EAX*4+0xd8]        ; pInactiveUnitList[act]
    0054317b  JZ 0x5431e6                     ; a null head skips the scan
    0054317d  MOV EDX,[EBP+8]                 ; the class, reloaded once
  node loop (0x543180): EAX = [ESI+0x10], the chain head; EBX = 0, the
  previous; the chain runs through record +0x30
    00543189  MOVZX ECX,DI                    ; the type key, once per chain
    00543190  CMP [EAX+8],ECX / JNZ next      ; the record type word
    00543195  MOVZX EDI,DX                    ; the class key, zero-extended
    00543198  CMP [EAX+0xc],EDI / JZ unlink   ; the record class word
    0054319d  EBX = EAX; EAX = [EAX+0x30]
    005431a4  JNZ 0x543190                    ; the loop re-enters at the CMP
    005431a6  MOV DI,[EBP-4]                  ; the saved word restored
    005431aa  ESI = [ESI+0x14]; JNZ node loop
  unlink (0x5431ba): head or previous +0x30 takes the record's +0x30, then
    005431cd  PUSH 0; EDX = the record; ECX = [game+0x1c], the pool
    005431d7  PUSH 0x324; PUSH 0x6e0bc8       ; ".\UNIT\SUnitInactive.cpp"
    005431e1  CALL 0x40b480                   ; the free wrapper, line 0x324
    005431e6  POP ESI / POP EDI / POP EBX / MOV ESP,EBP / POP EBP / RET 8

The type-1 delegation runs `FUN_00541c50` (collision.md batch 28: the first
monster record of the act whose +8 equals the class is unlinked and freed,
one record per call). The scan path picks the act's list at game+0xd8, walks
the nodes through +0x14 and each node's chain at +0x10 through record +0x30,
and drops the first record whose +8 equals the type word and +0xc equals the
class word, through the free wrapper with the pool at game+0x1c, the file
literal 0x6e0bc8 and line 0x324. Two widths matter: the type key is loaded
once per chain (0x543189) and the node loop re-enters at the CMP (0x5431a4),
so 0x543195 rewriting DI with the class word shows up nowhere inside the
chain, and 0x5431a6 restores it before the next node loads; the class key
compares as the zero-extended DX, so a class word with bits above the word
still matches a record whose +0xc holds the low word. The record type field
compares as the full dword, so a record carrying 0x00020002 does not match
type 2.

`XrefsTo 0x543140` on 2026-12-17 lists five call sites in four callers:
0x58c048 in `FUN_0058c000` (the Ancient sweep, EDX 1, the id from the quest
record behind it), 0x596d50 in `FUN_00596ca0` (Tristram Cain, class 0x92,
act 0), 0x58949c and 0x589515 in `FUN_005893e0` (classes 0x200 and 0x202,
act 4) and 0x5897ad in `FUN_00589580` (class 0x20f, act 4). Each pushes the
act, the class and type 1, so the traced callers take the delegation; the
scan path is modelled from the bytes as written.

The two helpers are hooked as recorders, so what this claims is the function
itself: which path a type word takes, the keys each record is compared
against, the two compare widths, the unlink slot, the words the free call
pushes over the frame, and the registers the RET keeps. 50 planted bugs are
checked: the delegation (skipped, the type test on the dword, the act and
class swapped in the handover, the residuals), the scan (the table slot, the
act index, the chain offsets, the compare offsets, the class test dropped,
the type test masking the record, the class test on the whole dword), the
unlink (skipped, the head test ignored, the wrong slot), the free (skipped,
the tag, the line word, the zero word, the pool, the target, the frame
words), the residuals per path (EAX, ECX, EDX, EBX, ESI, EDI, EBP), the
frame and stack (the saved words, the type word as a dword, ESP off by
four, the edges below and above written, a write past a block).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

import emu

FUNC = 0x543140
NAME = "inactive_unit_remove"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec83ec085357"      # PUSH EBP, frame, EBX, EDI
                      "668bfa6683ff01"        # MOV DI,DX, CMP DI,1
                      "66897dfc894df87515")   # the saved words, JNZ
TAIL_AT = FUNC + 0xA6                         # 0x5431e6
TAIL = bytes.fromhex("5e5f5b8be55dc20800")    # POP ESI/EDI/EBX, MOV ESP,EBP, POP EBP, RET 8
TEARDOWN = 0x541C50                           # the monster-record drop (collision.md)
FREE = 0x40B480                               # the free wrapper, three stack words
TAG = 0x6E0BC8                                # ".\UNIT\SUnitInactive.cpp"
TAG_TEXT = ".\\UNIT\\SUnitInactive.cpp"
LINE = 0x324                                  # the source line the free carries
TEARDOWN_RET = 0x543165                       # what the delegation CALL leaves
FREE_RET = 0x5431E6                           # what the free CALL leaves
TEARDOWN_ANS = 0x5A5A5A5A
FREE_ANS = 0xA5A5A5A5
GAME = 0x24000000                             # the game block
GAME_SIZE = 0x100
POOL_OFF = 0x1C                               # game+0x1c, the pool the free gets
TABLE_OFF = 0xD8                              # pInactiveUnitList[5]
NODES = 0x24010000                            # the list nodes
NODE_SIZE = 0x18
NODE_COUNT = 3
NODES_SIZE = NODE_SIZE * NODE_COUNT
NODE_CHAIN = 0x10                             # node+0x10, the record chain head
NODE_NEXT = 0x14                              # node+0x14, the next node
RECS = 0x24020000                             # the records
REC_SIZE = 0x38
REC_COUNT = 4
RECS_SIZE = REC_SIZE * REC_COUNT
REC_TYPE = 8                                  # record+8, the type word
REC_CLASS = 0xC                               # record+0xc, the class word
REC_NEXT = 0x30                               # record+0x30, the next link
POOL = 0x25000000                             # the pool sentinel base
EDGE = 0x10                                   # the bytes read on either side
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                      # the return word over the two stack args
ESP_AFTER_RET = ENTRY_ESP + 12                # RET 8 pops the return word and the args
WINDOW = 0x30                                 # the frame plus the residual call words
ABOVE = 0x20                                  # the caller side of the entry ESP
FRAME_EBP = 0x2C                              # the PUSH EBP, at the top of the window
FRAME_TYPE = 0x28                             # [EBP-4], the type word (two bytes)
FRAME_GAME = 0x24                             # [EBP-8], the saved game
FRAME_EBX = 0x20                              # [EBP-0xc], the pushed EBX
FRAME_EDI = 0x1C                              # [EBP-0x10], the pushed EDI
FRAME_ESI = 0x18                              # [EBP-0x14], the pushed ESI / the call word
FRAME_FREE_ZERO = 0x14                        # the free's PUSH 0
FRAME_FREE_LINE = 0x10                        # the free's PUSH 0x324
FRAME_FREE_TAG = 0x0C                         # the free's PUSH 0x6e0bc8
FRAME_FREE_RET = 0x08                         # what the free CALL leaves
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
BLOCKS = ((GAME, GAME_SIZE + EDGE), (NODES, NODES_SIZE + EDGE),
          (RECS, RECS_SIZE + EDGE))
NAMES = ("game", "nodes", "recs")
OBSERVABLES = NAMES + ("below", "above", "calls", "esp") + REGISTERS

MUTATIONS = ("teardown_skipped", "teardown_type_test_dword",
             "teardown_act_is_class_byte", "teardown_class_is_act",
             "teardown_eax_kept", "teardown_edx_is_class",
             "teardown_ecx_zeroed", "teardown_ebx_not_kept",
             "teardown_edi_not_kept", "teardown_frame_ret_word_lost",
             "scan_table_offset_is_dc", "scan_act_index_dropped",
             "scan_chain_offset_is_8", "scan_node_next_offset_is_0",
             "scan_record_next_offset_is_58", "scan_type_offset_is_c",
             "scan_class_test_dropped", "scan_type_test_masks_record",
             "scan_class_test_full_dword", "unlink_skipped",
             "unlink_head_test_ignored", "unlink_prev_write_to_head",
             "free_skipped", "free_tag_is_c4", "free_line_word_dropped",
             "free_zero_word_is_ff", "free_ecx_is_game",
             "free_pool_offset_is_18",
             "free_edx_is_next", "free_ret_word_lost",
             "null_list_eax_kept", "null_list_edx_is_class",
             "null_list_ecx_zeroed", "walked_eax_kept",
             "walked_ecx_is_entry", "walked_edx_is_entry",
             "ebx_not_kept", "esi_not_kept", "edi_not_kept",
             "ebp_not_kept", "esp_off_by_four", "saved_ebp_word_lost",
             "frame_game_word_lost", "frame_type_word_is_dword",
             "esi_saved_word_lost", "below_edge_written",
             "above_arg_word_clobbered", "game_written_past",
             "nodes_written_past", "recs_written_past")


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


def incoming_of(seed, type_dword):
    """The registers the entry sees: the game in ECX, the type in EDX."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": GAME, "edx": type_dword,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def image(case):
    """The dwords a case puts in the fake blocks."""
    words = {}
    for base, size in BLOCKS:
        block = pattern(size, (case["seed"] + base // 0x10000) & 0x7F)
        for offset in range(0, size, 4):
            words[base + offset] = int.from_bytes(block[offset:offset + 4], "little")
    words[GAME + POOL_OFF] = POOL + case["seed"]
    for index, address in enumerate(case["table"]):
        words[GAME + TABLE_OFF + 4 * index] = address
    for index, node in enumerate(case["nodes"]):
        base = NODES + NODE_SIZE * index
        words[base + NODE_CHAIN] = (RECS + REC_SIZE * node["chain"][0]
                                    if node["chain"] else 0)
        words[base + NODE_NEXT] = (NODES + NODE_SIZE * node["next"]
                                   if node["next"] is not None else 0)
    for index, rec in enumerate(case["recs"]):
        base = RECS + REC_SIZE * index
        words[base + REC_TYPE] = rec[0]
        words[base + REC_CLASS] = rec[1]
    for _index, node in enumerate(case["nodes"]):
        chain = node["chain"]
        for position, rec_index in enumerate(chain):
            following = (RECS + REC_SIZE * chain[position + 1]
                         if position + 1 < len(chain) else 0)
            words[RECS + REC_SIZE * rec_index + REC_NEXT] = following
    return Mem(words)


def build(seed, type_dword, cls, act, nodes, recs):
    """One case: the type word, the class, the act and the lists behind it.
    The table carries the act's head only; the other slots stay 0."""
    table = [0] * 5
    if nodes:
        table[act] = NODES
    case = {"seed": seed, "incoming": incoming_of(seed, type_dword),
            "cls": cls, "act": act, "nodes": nodes, "recs": recs,
            "table": table}
    case["mem"] = image(case)
    return case


def node(chain, next_=None):
    return {"chain": tuple(chain), "next": next_}


SHAPES = (
    # the delegation shapes, the first with the live list behind it
    (1, 0x92, 0, [node((0, 1))], ((2, 0x92), (0, 0x92))),
    (0x00020001, 0x20F, 2, [node((0,))], ((0x20F, 0x92),)),
    (1, 0x200, 4, [node((0,))], ((4, 0x20F),)),
    # the scan: null head, empty chain, no match
    (2, 0x92, 0, [], ()),
    (5, 0x92, 1, [node(())], ()),
    (2, 0x92, 3, [node((0, 1, 2, 3))],
     ((2, 0x999), (3, 0x92), (9, 2), (0x92, 2))),
    # the scan: matches at the head and mid chain
    (2, 0x200, 4, [node((0, 1))], ((2, 0x200), (2, 0x201))),
    (2, 0x200, 4, [node((0, 1, 2))], ((3, 0x92), (2, 0x200), (2, 0x200))),
    # the scan: the two compare widths
    (2, 0x300, 4, [node((0,))], ((0x00020002, 0x300),)),
    (2, 0x00010200, 4, [node((0,))], ((2, 0x200),)),
    (2, 0x00010300, 1, [node((0,))], ((0x00020002, 0x300),)),
    # two nodes, the match in the second node's chain
    (4, 0x20F, 4, [node((0,), 1), node((1, 2))],
     ((5, 0x92), (4, 0x777), (4, 0x20F))),
    # two nodes, the second with no chain
    (2, 0x92, 1, [node((0,), 1), node(())], ((2, 0x999),)),
    # type 0, the match after one miss
    (0, 0x92, 2, [node((0, 1, 2))], ((1, 0x999), (0, 0x92), (0, 0x92))),
    # the head unlink with a record behind it
    (2, 0x20F, 0, [node((0, 1))], ((2, 0x20F), (2, 0x20F))),
    # a late match, after a class miss and a type miss
    (2, 0x300, 1, [node((0, 1, 2))],
     ((2, 0x999), (3, 0x999), (2, 0x300))),
)


def fixed_cases():
    """The shapes enumerated before the random ones."""
    return tuple(build(index + 1, *shape) for index, shape in enumerate(SHAPES))


def make_case(rng, seed):
    """A shape drawn at random from the same safe family."""
    type_dword = rng.choice((1, 0x00020001, 0x00010000, 2, 0, 4, 5))
    cls = rng.choice((0x92, 0x200, 0x202, 0x20F, 0x300, 0x999))
    act = rng.randrange(5)
    typ = type_dword & 0xFFFF
    form = rng.choice(("null", "empty", "nomatch", "head", "mid",
                       "type_hi", "class_hi", "twonode_match",
                       "twonode_nomatch", "late"))
    if form == "type_hi":
        # the record type carries bits above the word, so it does not match
        lists = ([node((0,))], ((typ | 0x00020000, cls),))
    elif form == "class_hi":
        # the class carries bits above the word; the record holds the low
        cls = (cls & 0xFFFF) | 0x00010000
        lists = ([node((0,))], ((2, cls & 0xFFFF),))
    else:
        lists = {
            "null": ([], ()),
            "empty": ([node(())], ()),
            "nomatch": ([node((0, 1, 2))], ((2, 0x999), (3, 0x92), (9, 2))),
            "head": ([node((0, 1))], ((2, 0x200), (2, 0x201))),
            "mid": ([node((0, 1, 2))], ((3, 0x92), (2, 0x200), (2, 0x200))),
            "twonode_match": ([node((0,), 1), node((1, 2))],
                              ((5, 0x92), (4, 0x777), (4, 0x20F))),
            "twonode_nomatch": ([node((0,), 1), node(())], ((2, 0x999),)),
            "late": ([node((0, 1, 2))],
                     ((2, 0x999), (3, 0x999), (2, 0x300))),
        }[form]
    nodes, recs = lists
    return build(seed, type_dword, cls, act, nodes, recs)


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case only."""
    incoming = case["incoming"]
    mem = image(case)
    typ = incoming["edx"] & 0xFFFF
    cls = case["cls"] & MASK
    act = case["act"] & 0xFF
    steps = []

    frame = bytearray(pattern(WINDOW, case["seed"]))
    frame[FRAME_EBP:FRAME_EBP + 4] = \
        dword(0 if mutation == "saved_ebp_word_lost" else incoming["ebp"])
    if mutation == "frame_type_word_is_dword":
        frame[FRAME_TYPE:FRAME_TYPE + 4] = dword(incoming["edx"])
    else:
        frame[FRAME_TYPE:FRAME_TYPE + 2] = word(typ)
    frame[FRAME_GAME:FRAME_GAME + 4] = \
        dword(0 if mutation == "frame_game_word_lost" else incoming["ecx"])
    frame[FRAME_EBX:FRAME_EBX + 4] = dword(incoming["ebx"])
    frame[FRAME_EDI:FRAME_EDI + 4] = dword(incoming["edi"])
    if mutation == "below_edge_written":
        frame[0:4] = dword(MASK)

    one = typ == 1
    if mutation == "teardown_type_test_dword":
        one = (incoming["edx"] & MASK) == 1
    if one:
        # the delegation, 0x543158..0x54316a
        if mutation != "teardown_skipped":
            hand_act = (cls if mutation == "teardown_act_is_class_byte"
                        else act) & 0xFF
            hand_class = act if mutation == "teardown_class_is_act" else cls
            steps.append(("teardown",
                          (incoming["eax"] & 0xFFFFFF00) | hand_act,
                          hand_class & MASK, incoming["ecx"],
                          incoming["edx"], incoming["ecx"]))
            frame[FRAME_ESI:FRAME_ESI + 4] = \
                dword(0 if mutation == "teardown_frame_ret_word_lost"
                      else TEARDOWN_RET)
        eax = incoming["eax"] if mutation == "teardown_eax_kept" \
            else TEARDOWN_ANS
        ecx = 0 if mutation == "teardown_ecx_zeroed" else incoming["ecx"]
        edx = cls if mutation == "teardown_edx_is_class" else incoming["edx"]
        ebx = cls if mutation == "teardown_ebx_not_kept" else incoming["ebx"]
        edi = incoming["ecx"] if mutation == "teardown_edi_not_kept" \
            else incoming["edi"]
        esi = incoming["esi"]
        ebp = incoming["ebp"]
    else:
        # the scan, 0x54316d..0x5431e6
        frame[FRAME_ESI:FRAME_ESI + 4] = \
            dword(0 if mutation == "esi_saved_word_lost" else incoming["esi"])
        table_at = GAME + (0xDC if mutation == "scan_table_offset_is_dc"
                           else TABLE_OFF)
        index = 0 if mutation == "scan_act_index_dropped" else act
        chain_at = 0x08 if mutation == "scan_chain_offset_is_8" else NODE_CHAIN
        node_next_at = 0x00 if mutation == "scan_node_next_offset_is_0" \
            else NODE_NEXT
        rec_next_at = 0x58 if mutation == "scan_record_next_offset_is_58" \
            else REC_NEXT
        type_at = REC_CLASS if mutation == "scan_type_offset_is_c" else REC_TYPE
        ecx_walk = incoming["ecx"]
        edx_walk = cls
        eax = act
        node0 = mem.r32(table_at + index * 4)
        walked = node0 != 0
        rec = 0
        pool = 0
        removed = False
        cursor = node0
        while cursor:
            eax = mem.r32(cursor + chain_at)
            prev = 0
            if eax:
                ecx_walk = typ                  # 0x543189, once per chain
                while True:
                    field = mem.r32(eax + type_at)
                    if mutation == "scan_type_test_masks_record":
                        field &= 0xFFFF
                    hit = field == ecx_walk
                    if hit and mutation != "scan_class_test_dropped":
                        class_key = (edx_walk & MASK) \
                            if mutation == "scan_class_test_full_dword" \
                            else edx_walk & 0xFFFF
                        hit = mem.r32(eax + REC_CLASS) == class_key
                    if hit:
                        # the unlink and the free, 0x5431ba..0x5431e1
                        if mutation != "unlink_skipped":
                            if mutation == "unlink_head_test_ignored":
                                mem.w32(prev + rec_next_at,
                                        mem.r32(eax + rec_next_at))
                            elif mutation == "unlink_prev_write_to_head":
                                mem.w32(cursor + chain_at,
                                        mem.r32(eax + rec_next_at))
                            elif eax == mem.r32(cursor + chain_at):
                                mem.w32(cursor + chain_at,
                                        mem.r32(eax + rec_next_at))
                            else:
                                mem.w32(prev + rec_next_at,
                                        mem.r32(eax + rec_next_at))
                        rec = eax
                        if mutation != "free_skipped":
                            pool = mem.r32(GAME + (0x18
                                       if mutation == "free_pool_offset_is_18"
                                       else POOL_OFF))
                            if mutation == "free_ecx_is_game":
                                pool = GAME
                            tag = 0x6E0BC4 \
                                if mutation == "free_tag_is_c4" else TAG
                            if mutation == "free_line_word_dropped":
                                words = (tag, 0)
                            elif mutation == "free_zero_word_is_ff":
                                words = (tag, LINE, 0xFF)
                            else:
                                words = (tag, LINE, 0)
                            target = mem.r32(eax + rec_next_at) \
                                if mutation == "free_edx_is_next" else eax
                            steps.append(("free", pool, target, words))
                            frame[FRAME_FREE_ZERO:FRAME_FREE_ZERO + 4] = \
                                dword(0)
                            frame[FRAME_FREE_LINE:FRAME_FREE_LINE + 4] = \
                                dword(LINE)
                            frame[FRAME_FREE_TAG:FRAME_FREE_TAG + 4] = \
                                dword(tag)
                            frame[FRAME_FREE_RET:FRAME_FREE_RET + 4] = \
                                dword(0 if mutation == "free_ret_word_lost"
                                      else FREE_RET)
                        removed = True
                        break
                    prev = eax
                    eax = mem.r32(eax + rec_next_at)
                    if eax == 0:
                        break
            if removed:
                break
            cursor = mem.r32(cursor + node_next_at)
        if removed:
            eax = rec if mutation == "free_skipped" else FREE_ANS
            ecx = pool
            edx = mem.r32(rec + rec_next_at) \
                if mutation == "free_edx_is_next" else rec
        elif walked:
            eax = incoming["eax"] if mutation == "walked_eax_kept" else 0
            ecx = incoming["ecx"] if mutation == "walked_ecx_is_entry" \
                else ecx_walk
            edx = incoming["edx"] if mutation == "walked_edx_is_entry" \
                else edx_walk
        else:
            eax = incoming["eax"] if mutation == "null_list_eax_kept" else act
            ecx = 0 if mutation == "null_list_ecx_zeroed" else incoming["ecx"]
            edx = cls if mutation == "null_list_edx_is_class" else incoming["edx"]
        ebx = 0 if mutation == "ebx_not_kept" else incoming["ebx"]
        esi = 0 if mutation == "esi_not_kept" else incoming["esi"]
        edi = 0 if mutation == "edi_not_kept" else incoming["edi"]
        ebp = 0 if mutation == "ebp_not_kept" else incoming["ebp"]

    above = bytearray(pattern(ABOVE, (case["seed"] + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(0 if mutation == "above_arg_word_clobbered" else cls)
    above[8:12] = dword(case["act"])
    whole = {"below": bytes(frame), "above": bytes(above), "calls": steps,
             "esp": ENTRY_ESP + 8 if mutation == "esp_off_by_four"
             else ESP_AFTER_RET}
    for name, (base, size) in zip(NAMES, BLOCKS, strict=False):
        whole[name] = mem.block(base, size)
    if mutation == "game_written_past":
        block = whole["game"]
        whole["game"] = block[:GAME_SIZE] + dword(MASK) + block[GAME_SIZE + 4:]
    if mutation == "nodes_written_past":
        block = whole["nodes"]
        whole["nodes"] = block[:NODES_SIZE] + dword(MASK) + block[NODES_SIZE + 4:]
    if mutation == "recs_written_past":
        block = whole["recs"]
        whole["recs"] = block[:RECS_SIZE] + dword(MASK) + block[RECS_SIZE + 4:]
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
    """One emulator with the delegation and the free wrapper hooked; each
    case refills the fake blocks and the frame sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in ((STOCK_AT, STOCK, "head"), (TAIL_AT, TAIL, "tail")):
            if bytes(machine.read(at, len(stock))) != stock:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(stock)} "
                                 f"{what} bytes the oracle rebuilds")
        if machine.cstr(TAG) != TAG_TEXT:
            raise SystemExit(f"0x{TAG:08x} does not hold {TAG_TEXT!r}")
        self.seen = ()
        machine.hook(TEARDOWN, self.teardown_call, 0)
        machine.hook(FREE, self.free_call, 3)

    def teardown_call(self, machine):
        """Take the handover the entry builds for FUN_00541c50."""
        mu = machine.mu
        self.seen += (("teardown",
                       mu.reg_read(UC_X86_REG_EAX),
                       mu.reg_read(UC_X86_REG_EBX),
                       mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX),
                       mu.reg_read(UC_X86_REG_EDI)),)
        return TEARDOWN_ANS

    def free_call(self, machine):
        """Take the pool, the target and the three words of the free."""
        self.seen += (("free", machine.mu.reg_read(UC_X86_REG_ECX),
                       machine.mu.reg_read(UC_X86_REG_EDX),
                       tuple(machine.arg(i) for i in range(3))),)
        return FREE_ANS

    def run(self, case):
        """A case dict: call the entry and read back what it left."""
        machine = self.machine
        mu = machine.mu
        self.seen = ()
        for base, size in BLOCKS:
            mu.mem_write(base, case["mem"].block(base, size))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, case["seed"]))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE, (case["seed"] + 1) & 0x7F))
        machine.call(FUNC, case["cls"], case["act"], limit=1_000_000,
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