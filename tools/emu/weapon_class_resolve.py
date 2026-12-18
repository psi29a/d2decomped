# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064f060 (weapon_class_resolve) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python weapon_class_resolve.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0064f060

`FUN_0064f060` (0x64f060..0x64f378, `ret 0x18`) is the resolver compcode.md
describes at :87, :99, :115 and :133. It answers a weapon-class token dword
and writes the token pointer of that dword through its last argument.

    EAX unit, class, mode, inventory and the index cell, plain frame, ret 0x18
    0064f064  the type at [ebp+0xc]: 0 the player block, 1 the monster block,
              2 "hth ", anything else writes 0 into the index cell
    0064f08f  the monster: FUN_00451fe0(class) is a MonStats2 row (plain RET,
              ECX the class); a null row is "hth ". Modes 0 and 0xc test
              row+0x6 against the byte at 0x6ce268 and take "hth " when the
              bit is clear. Otherwise row+0x10 is the answer
    0064f0fe  the player: the component scan reads the inventory's slots 4
              and 5 through FUN_0063bde0, keeps a usable FUN_0062a4e0 item,
              returns 0 without touching the index cell when slot 4 is usable
              and is not item type 4, and reads FUN_00628660 for the
              component byte of the item it keeps
    0064f166  the MonStats row is class * 0xc4 + [[0x744304]+0xbc4] while the
              class sits inside [[0x744304]+0xbc8], and 0 otherwise
    0064f18a  the special path needs a mode outside 0 and 0x11, a kept item
              and a component of 5 or 6; otherwise the row's +0x4c answers
    0064f1b5  the special path re-reads both slots, zeroes each one FUN_0062a4e0
              rejects, and class 4 needs both to pass FUN_00629bb0(item, 0x2d)
    0064f20e  class 4 takes FUN_0063bef0(inventory) or, when that is 0,
              FUN_0063d1d0(inventory, slot4) and then the slot-4 item itself;
              FUN_00629fe0 maps it and the mapping lands in the caller's
              inventory argument slot, the second item is the slot-5 item when
              it equals the first and the slot-4 item otherwise, and the pair
              of mappings picks 1js, 1jt, 1st or 1ss
    0064f2d8  class 6 answers "ht2 " once both items pass FUN_00629bb0
    0064f312  the fallback reads FUN_0063d340(unit, the inventory cell): 2 takes
              FUN_00628530, anything else FUN_00628500, both on the carried item
    0064f35f  the plain answer is the MonStats row's +0x4c, read even when the
              class put that row at 0 and so faults in game.exe
    0064f020  FUN_0064f020 is weapon_class_from_token (names.tsv): one stack
              word, the thirteen-entry table at 0x6eb748

The stack-argument counts come from the callees' own epilogues: `ret 4` for
`FUN_0062a4e0`, `FUN_00628660`, `FUN_0063bef0`, `FUN_00629fe0`,
`FUN_00628500`, `FUN_00628530` and `FUN_0064f020`, `ret 8` for `FUN_0063bde0`,
`FUN_00629bb0`, `FUN_0063d1d0` and `FUN_0063d340`; `FUN_00451fe0` is plain
`RET` and takes ECX.

The rig owns the unit, the inventory, two item blocks, a MonStats2 row, the
MonStats rows behind a fake table at 0x744304 and the index cell, which starts
at a sentinel so a path that leaves it alone shows. The observables are the
ordered calls, the answer in EAX and the index cell afterwards.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP

FUNC = 0x64F060
NAME = "weapon_class_resolve"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
TYPE_PLAYER = 0
TYPE_MONSTER = 1
TYPE_OBJECT = 2
HTH = 0x20687468            # "hth "
HT2 = 0x20327468            # "ht2 "
ONE_JS = 0x20736A31         # "1js "
ONE_JT = 0x20746A31         # "1jt "
ONE_ST = 0x20747331         # "1st "
ONE_SS = 0x20737331         # "1ss "
SLOT_WEAPON = 4
SLOT_OFFHAND = 5
ITEM_TYPE_WEAPON = 4
CLS_TWO_HANDED = 4
CLS_BOW = 6
MODE_PLAIN = 0
MODE_KICK = 0x11
MODE_MONSTER_A = 0
MODE_MONSTER_B = 0xC
COMP_ONE = 5
COMP_TWO = 6
SHORT_TWO = 2
SHORT_THREE = 3
HANDS_TWO = 2
ROW_FLAG = 0x6              # the MonStats2 byte the monster modes test
ROW_CODE = 0x10             # the MonStats2 word that answers a monster
ROW_WORD = 0x4C             # the MonStats word that answers a player
MONSTATS_STRIDE = 0xC4
ROW_COUNT = 8
INDEX_INIT = 0xA5A5A5A5

MONSTATS2_ROW = 0x451FE0    # ECX the class, plain RET
TOKEN = 0x64F020            # weapon_class_from_token, one stack word
SLOT_ITEM = 0x63BDE0        # (inventory, slot), two stack words
USABLE = 0x62A4E0           # one stack word
COMPONENT = 0x628660        # one stack word
NOT_GOLD = 0x629BB0         # (item, 0x2d), two stack words
HAND_ITEM = 0x63BEF0        # one stack word
EQUIP_ITEM = 0x63D1D0       # (inventory, item), two stack words
SHORT_MAP = 0x629FE0        # one stack word, answers a word
HAND_STATE = 0x63D340       # (unit, inventory cell), two stack words
TWO_HANDED_WCLASS = 0x628530   # item_2handedwclass, one stack word
ITEM_WORD = 0x628500           # the item record's +0xc0, one stack word
LIMIT = 400000
KEYS = ("calls", "eax", "index")
# the thirteen-entry table at 0x6eb748, read out of the image; the oracle
# answers each key with a fixed pointer so the log names the lookup
TOKENS = {ONE_JS: 0x1101, ONE_JT: 0x1102, ONE_SS: 0x1103, ONE_ST: 0x1104,
          HT2: 0x1105, HTH: 0x1106, 0x20736831: 0x1107, 0x20746831: 0x1108,
          0x20776F62: 0x1109, 0x20736832: 0x110A}


def out(calls, eax, index):
    """One modelled run's observables."""
    return {"calls": tuple(calls), "eax": eax, "index": index}


def parse(case, mutation, rig):
    """The model: the same path game.exe takes, its calls, its answer, its cell."""
    (type_, cls, mode, has_inv, spec4, spec5, row, mask, hand, equip,
     hands, w2h, w1h, code) = case
    calls = []

    def token(value):
        calls.append(("token", (value, TOKENS.get(value, 0))))
        return TOKENS.get(value, 0)

    def hth():
        cell = token(HTH)
        return out(calls, HTH, cell)

    def plain():
        value = 0 if row_ptr == 0 else code
        cell = token(value)
        return out(calls, value, cell)

    def fallback():
        cell_value = rig.cell
        calls.append(("hands", (rig.unit, cell_value)))
        two = hands == HANDS_TWO
        if mutation == "hands_gate_wrong":
            two = hands != 0
        value = w2h if two else w1h
        if mutation == "hands_answer_swapped":
            value = w1h if two else w2h
        calls.append(("w2h" if two else "w1h", (carry, value)))
        cell = token(value)
        return out(calls, value, cell)

    kind = type_
    if mutation == "type_player_missed":
        kind = 3 if type_ == TYPE_PLAYER else kind
    elif mutation == "type_object_missed":
        kind = 3 if type_ == TYPE_OBJECT else kind
    if kind not in (TYPE_PLAYER, TYPE_MONSTER, TYPE_OBJECT):
        if mutation == "type_else_index_kept":
            return out(calls, 0, INDEX_INIT)
        return out(calls, 0, 0)

    if kind == TYPE_MONSTER:
        block = rig.row if row else 0
        calls.append(("row", (cls, block)))
        if block == 0 and mutation != "monster_row_null_code":
            return hth()
        modes = (MODE_MONSTER_A, MODE_MONSTER_B)
        if mutation == "monster_mode_set_wrong":
            modes = (MODE_PLAIN, MODE_KICK)
        checked = mode in modes
        if mutation == "monster_flag_gate_dropped":
            checked = False
        if mutation == "monster_flag_gate_inverted":
            checked = mode not in modes
        flag = row[0] if row else 0
        bit = flag & mask if mutation != "monster_mask_off" else flag
        if checked and bit == 0:
            return hth()
        value = row[1] if row else 0
        if mutation == "monster_row_offset_wrong":
            value = (value + 1) & 0xFFFFFFFF
        cell = token(value)
        return out(calls, value, cell)

    if kind == TYPE_OBJECT:
        return hth()

    # ---- the player ---------------------------------------------------
    comp = 0
    carry = 0
    went = False
    if has_inv:
        item4 = rig.item_a if spec4 else 0
        calls.append(("slot", (rig.inv_arg, SLOT_WEAPON)))
        if item4:
            calls.append(("usable", (item4,)))
            if spec4[0] or mutation == "player_usable_ignored":
                if spec4[1] != ITEM_TYPE_WEAPON:
                    if mutation != "player_type4_check_dropped":
                        return out(calls, 0, INDEX_INIT)
                comp = spec4[2]
                calls.append(("comp", (item4, comp)))
                pairs = (COMP_ONE, COMP_TWO)
                if mutation == "player_comp_gate_wrong":
                    pairs = (COMP_ONE,)
                if comp in pairs:
                    carry = item4
                    went = True
    if not went and has_inv:
        if mutation == "player_slot5_dropped":
            carry = 0
        else:
            item5 = rig.item_b if spec5 else 0
            calls.append(("slot", (rig.inv_arg, SLOT_OFFHAND)))
            if item5:
                calls.append(("usable", (item5,)))
                if spec5[0] or mutation == "player_usable_ignored":
                    comp = spec5[2]
                    calls.append(("comp", (item5, comp)))
                    carry = item5

    row_ptr = rig.rows + cls * MONSTATS_STRIDE if 0 <= cls < ROW_COUNT else 0
    modes = (MODE_PLAIN, MODE_KICK)
    if mutation == "player_mode_gate_wrong":
        modes = (MODE_PLAIN,)
    special = (mode not in modes and carry != 0
               and comp in (COMP_ONE, COMP_TWO))
    if mutation == "player_mode_gate_dropped":
        special = carry != 0 and comp in (COMP_ONE, COMP_TWO)
    elif mutation == "player_mode_gate_inverted":
        special = mode in modes
    elif mutation == "player_component_gate_dropped":
        special = mode not in modes and carry != 0
    if not special:
        return plain()

    item4 = rig.item_a if spec4 else 0
    item5 = rig.item_b if spec5 else 0
    calls.append(("slot", (rig.inv_arg, SLOT_WEAPON)))
    calls.append(("usable", (item4,)))
    calls.append(("slot", (rig.inv_arg, SLOT_OFFHAND)))
    calls.append(("usable", (item5,)))
    if not (spec4 and spec4[0]) and mutation != "player_usable_ignored":
        item4 = 0
    if not (spec5 and spec5[0]) and mutation != "player_usable_ignored":
        item5 = 0

    cls_pick = cls
    if mutation == "player_class4_gate_wrong":
        cls_pick = 5
    elif mutation == "player_class6_dropped":
        cls_pick = 7 if cls == CLS_BOW else cls
    if cls_pick == CLS_TWO_HANDED:
        if both_pass(rig, item4, item5, mutation, calls):
            pass
        else:
            return fallback()
        held = {"a": rig.item_a, "b": rig.item_b}.get(hand, 0)
        if mutation == "player_hand_equip_swapped":
            held = {"a": rig.item_a, "b": rig.item_b}.get(equip, 0)
        calls.append(("hand", (rig.inv_arg, held)))
        if held == 0:
            calls.append(("equip", (rig.inv_arg, item4)))
            held = item4
            if mutation == "player_equip_result_used":
                held = rig.equip_answer
        first = held
        short_a = spec_of(rig, first)[4] if spec_of(rig, first) else 0
        calls.append(("short", (first, short_a)))
        rig.cell = short_a
        second = item5 if first == item4 else item4
        if mutation == "player_second_item_wrong":
            second = item4
        short_b = spec_of(rig, second)[4] if spec_of(rig, second) else 0
        calls.append(("short", (second, short_b)))
        pair = (short_a, short_b)
        if mutation == "player_short_map_swapped":
            pair = (short_b, short_a)
        if pair == (SHORT_TWO, SHORT_TWO):
            value = ONE_SS
        elif pair == (SHORT_TWO, SHORT_THREE):
            value = ONE_JS if mutation != "token_choice_one_jt" else ONE_JT
        elif pair[0] == SHORT_THREE and pair[1] == pair[0]:
            value = ONE_JT
        elif pair[0] == SHORT_THREE and pair[1] == SHORT_TWO:
            value = ONE_ST if mutation != "token_choice_st_to_ss" else ONE_SS
        else:
            value = ONE_SS
        if mutation == "token_choice_default_one_st":
            value = ONE_ST
        cell = token(value)
        return out(calls, value, cell)

    if cls_pick == CLS_BOW:
        if both_pass(rig, item4, item5, mutation, calls):
            pass
        else:
            return fallback()
        value = HT2
        cell = token(value)
        return out(calls, value, cell)

    return fallback()


def both_pass(rig, item4, item5, mutation, calls):
    """The two FUN_00629bb0(item, 0x2d) tests, the second only when the
    first answers nonzero. A zeroed item answers 0."""
    gold4 = rig.field(item4, 3)
    calls.append(("gold", (item4, 0x2D, gold4)))
    kept = gold4 != 0
    if mutation == "player_gold_gate_inverted":
        kept = gold4 == 0
    if not kept:
        return False
    gold5 = rig.field(item5, 3)
    calls.append(("gold", (item5, 0x2D, gold5)))
    kept = gold5 != 0
    if mutation == "player_gold_gate_inverted":
        kept = gold5 == 0
    return kept


def spec_of(rig, item):
    """The case's spec of one item block, None when the item is not one."""
    if item == rig.item_a:
        return rig.spec4
    if item == rig.item_b:
        return rig.spec5
    return None


class Rig:
    """The emulated game with a fake table, rows, items and index cell."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        self.calls = []
        self.unit = machine.alloc(0x100)
        self.inv = machine.alloc(0x200)
        self.item_a = machine.alloc(0x80)
        self.item_b = machine.alloc(0x80)
        self.row = machine.alloc(0x140)
        self.index = machine.alloc(4)
        self.table = machine.alloc(0x1000)
        self.rows = machine.alloc(MONSTATS_STRIDE * ROW_COUNT)
        self.spec4 = None
        self.spec5 = None
        self.held = 0
        self.equip_answer = 0
        self.hands = 0
        self.w2h = 0
        self.w1h = 0
        self.row_block = 0
        self.inv_arg = self.inv
        machine.hook(MONSTATS2_ROW, self.on_row, 0)
        machine.hook(TOKEN, self.on_token, 1)
        machine.hook(SLOT_ITEM, self.on_slot, 2)
        machine.hook(USABLE, self.on_usable, 1)
        machine.hook(COMPONENT, self.on_comp, 1)
        machine.hook(NOT_GOLD, self.on_gold, 2)
        machine.hook(HAND_ITEM, self.on_hand, 1)
        machine.hook(EQUIP_ITEM, self.on_equip, 2)
        machine.hook(SHORT_MAP, self.on_short, 1)
        machine.hook(HAND_STATE, self.on_hands, 2)
        machine.hook(TWO_HANDED_WCLASS, self.on_w2h, 1)
        machine.hook(ITEM_WORD, self.on_w1h, 1)

    # ---- the hooked helpers -----------------------------------------
    def on_row(self, machine):
        cls = machine.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("row", (cls, self.row_block)))
        return self.row_block

    def on_token(self, machine):
        value = machine.arg(0)
        answer = TOKENS.get(value, 0)
        self.calls.append(("token", (value, answer)))
        return answer

    def on_slot(self, machine):
        inv = machine.arg(0)
        slot = machine.arg(1)
        self.calls.append(("slot", (inv, slot)))
        spec = self.spec4 if slot == SLOT_WEAPON else self.spec5
        block = self.item_a if slot == SLOT_WEAPON else self.item_b
        return 0 if (inv == 0 or spec is None) else block

    def on_usable(self, machine):
        item = machine.arg(0)
        self.calls.append(("usable", (item,)))
        return self.flag(item, 0)

    def on_comp(self, machine):
        item = machine.arg(0)
        self.calls.append(("comp", (item, self.field(item, 2))))
        return self.field(item, 2)

    def on_gold(self, machine):
        item = machine.arg(0)
        kind = machine.arg(1)
        answer = self.field(item, 3)
        self.calls.append(("gold", (item, kind, answer)))
        return answer

    def on_hand(self, machine):
        inv = machine.arg(0)
        self.calls.append(("hand", (inv, self.held)))
        return self.held

    def on_equip(self, machine):
        inv = machine.arg(0)
        item = machine.arg(1)
        self.calls.append(("equip", (inv, item)))
        return self.equip_answer

    def on_short(self, machine):
        item = machine.arg(0)
        answer = self.field(item, 4)
        self.calls.append(("short", (item, answer)))
        return answer

    def on_hands(self, machine):
        unit = machine.arg(0)
        cell = machine.arg(1)
        self.calls.append(("hands", (unit, cell)))
        return self.hands

    def on_w2h(self, machine):
        item = machine.arg(0)
        self.calls.append(("w2h", (item, self.w2h)))
        return self.w2h

    def on_w1h(self, machine):
        item = machine.arg(0)
        self.calls.append(("w1h", (item, self.w1h)))
        return self.w1h

    def flag(self, item, index):
        spec = spec_of(self, item)
        return 1 if (spec is not None and spec[index]) else 0

    def field(self, item, index):
        spec = spec_of(self, item)
        return spec[index] if spec is not None else 0

    # ---- one run ------------------------------------------------------
    def install(self, case):
        (type_, cls, mode, has_inv, spec4, spec5, row, mask, hand, equip,
         hands, w2h, w1h, code) = case
        machine = self.machine
        self.calls = []
        self.spec4 = spec4
        self.spec5 = spec5
        self.held = {"a": self.item_a, "b": self.item_b}.get(hand, 0)
        self.equip_answer = {"a": self.item_a, "b": self.item_b}.get(equip, 0)
        self.hands = hands
        self.w2h = w2h
        self.w1h = w1h
        self.row_block = self.row if row else 0
        self.inv_arg = self.inv if has_inv else 0
        machine.w32(self.item_a, spec4[1] if spec4 else 0)
        machine.w32(self.item_b, spec5[1] if spec5 else 0)
        machine.w32(self.row + ROW_CODE, row[1] if row else 0)
        machine.mu.mem_write(self.row + ROW_FLAG, bytes([row[0] if row else 0]))
        machine.w32(0x744304, self.table)
        machine.w32(self.table + 0xBC4, self.rows)
        machine.w32(self.table + 0xBC8, ROW_COUNT)
        for index in range(ROW_COUNT):
            machine.w32(self.rows + index * MONSTATS_STRIDE + ROW_WORD, code)
        machine.mu.mem_write(0x6CE268, bytes([mask]))
        machine.w32(self.index, INDEX_INIT)
        self.cell = self.inv_arg

    def run(self, case):
        """One run of FUN_0064f060 with the case installed."""
        self.install(case)
        machine = self.machine
        (type_, cls, mode, has_inv, spec4, spec5, row, mask, hand, equip,
         hands, w2h, w1h, code) = case
        answer = machine.call(FUNC, self.unit, type_, cls, mode, self.inv_arg,
                              self.index, ecx=0, limit=LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return: eip=0x{eip:08x}")
        return {"calls": tuple(self.calls), "eax": answer,
                "index": machine.r32(self.index)}


def case(typ=TYPE_PLAYER, cls=3, mode=1, has_inv=1, spec4=None, spec5=None,
         row=None, mask=1, hand=None, equip=None, hands=0, w2h=0x20736831,
         w1h=0x20736832, code=0x20736831):
    """One input set. A spec is (usable, item type, component, gold, short)."""
    return (typ, cls, mode, has_inv, spec4, spec5, row, mask, hand, equip,
            hands, w2h, w1h, code)


WEAPON = (1, 4, 5, 1, 2)
OFFHAND = (1, 4, 6, 1, 3)


def fixed_cases():
    """The three types, the unknown type, the monster's flag test, the scan
    and the four token pairs."""
    return [
        case(),                                                     # the plain player
        case(mode=0),                                               # the plain mode
        case(mode=0x11),                                            # the kick mode
        case(spec4=WEAPON),                                         # the slot-4 component
        case(spec4=OFFHAND),                                        # the slot-5 read
        case(spec4=WEAPON, spec5=OFFHAND),                          # both slots
        case(spec4=(1, 1, 5, 1, 2)),                                # not a weapon: 0
        case(spec4=(0, 4, 5, 1, 2)),                                # unusable slot 4
        case(has_inv=0),                                            # no inventory
        case(typ=TYPE_OBJECT),                                     # "hth "
        case(typ=9),                                               # the index cell gets 0
        case(typ=TYPE_MONSTER, row=(1, 0x20736831)),               # the monster
        case(typ=TYPE_MONSTER, row=(0, 0x20736831)),               # the bit clear
        case(typ=TYPE_MONSTER, row=(1, 0x20736831), mode=MODE_MONSTER_B),
        case(typ=TYPE_MONSTER, row=(0, 0x20736832), mode=MODE_MONSTER_B),
        case(typ=TYPE_MONSTER, row=(1, 0x20736831), mode=MODE_KICK),
        case(typ=TYPE_MONSTER),                                    # a null row
        case(typ=TYPE_MONSTER, row=(1, 0x20736831), mode=MODE_MONSTER_A,
             mask=0xFE),
        case(spec4=WEAPON, spec5=OFFHAND, cls=CLS_TWO_HANDED, hand="a"),
        case(spec4=WEAPON, spec5=OFFHAND, cls=CLS_TWO_HANDED, hand="b"),
        case(spec4=WEAPON, spec5=OFFHAND, cls=CLS_TWO_HANDED, hand=None, equip="b"),
        case(spec4=WEAPON, spec5=OFFHAND, cls=CLS_TWO_HANDED, hand=None,
             equip=None, hands=2),
        case(spec4=WEAPON, spec5=OFFHAND, cls=CLS_BOW, hand="a"),
        case(spec4=(1, 4, 5, 0, 2), spec5=OFFHAND, cls=CLS_TWO_HANDED),
        case(spec4=WEAPON, spec5=(1, 4, 6, 0, 3), cls=CLS_BOW),
        case(spec4=WEAPON, spec5=OFFHAND, cls=7, hands=1),
        case(spec4=(1, 4, 6, 1, 2), spec5=(1, 4, 6, 1, 2),
             cls=CLS_TWO_HANDED, hand="a"),
        case(spec4=(1, 4, 6, 1, 3), spec5=(1, 4, 6, 1, 3),
             cls=CLS_TWO_HANDED, hand="a"),
        case(spec4=(1, 4, 6, 1, 2), spec5=(1, 4, 6, 1, 3),
             cls=CLS_TWO_HANDED, hand="a"),
        case(spec4=(1, 4, 6, 1, 3), spec5=(1, 4, 6, 1, 2),
             cls=CLS_TWO_HANDED, hand="a"),
        case(spec4=None, spec5=(1, 4, 3, 1, 2), mode=1),        # comp 3 keeps
        case(spec4=None, spec5=(1, 4, 3, 1, 2), mode=0),
        case(spec4=(1, 4, 5, 1, 2), spec5=None, mode=0x11),
    ]


MUTATIONS = (
    "type_player_missed", "type_object_missed", "type_else_index_kept",
    "monster_row_null_code", "monster_mode_set_wrong", "monster_flag_gate_dropped",
    "monster_flag_gate_inverted", "monster_mask_off", "monster_row_offset_wrong",
    "player_usable_ignored", "player_type4_check_dropped", "player_slot5_dropped",
    "player_comp_gate_wrong", "player_mode_gate_wrong", "player_mode_gate_dropped",
    "player_mode_gate_inverted", "player_component_gate_dropped",
    "player_class4_gate_wrong", "player_class6_dropped", "player_gold_gate_inverted",
    "player_hand_equip_swapped", "player_equip_result_used",
    "player_second_item_wrong", "player_short_map_swapped", "token_choice_one_jt",
    "token_choice_st_to_ss", "token_choice_default_one_st",
    "hands_gate_wrong", "hands_answer_swapped",
)


def random_case(rng):
    """Random types, classes, modes, slot specs, rows and answers."""
    def spec():
        if rng.random() < 0.25:
            return None
        return (rng.choice((0, 1, 1)), rng.choice((4, 4, 4, 1, 6)),
                rng.choice((5, 6, 5, 6, 3)), rng.choice((0, 1, 1)),
                rng.choice((2, 3, 2, 3, 7)))

    return case(
        typ=rng.choice((TYPE_PLAYER, TYPE_PLAYER, TYPE_PLAYER,
                         TYPE_MONSTER, TYPE_OBJECT, 9, 3)),
        cls=rng.choice((0, 1, 3, 4, 4, 6, 7)),
        mode=rng.choice((0, 1, 2, 0xC, 0x11, 3, 0x10)),
        has_inv=rng.choice((1, 1, 1, 0)),
        spec4=spec(),
        spec5=spec(),
        row=rng.choice((None, (0, 0x20736831), (1, 0x20736832),
                        (rng.randrange(256), rng.randrange(1 << 24)))),
        mask=rng.choice((0, 1, 1, 0x10, 0xFF)),
        hand=rng.choice((None, "a", "b", None)),
        equip=rng.choice((None, "a", "b", None)),
        hands=rng.choice((0, 1, 2, 2, 3)),
        w2h=rng.choice((0x20736831, 0x20746831, HT2)),
        w1h=rng.choice((0x20736832, HTH, 0x20776F62)),
        code=rng.choice((0x20736831, 0x20746831, 0x20736832, 0x20776F62)),
    )


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if key == "calls":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"call {index}: got={left!r} want={right!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, spec in enumerate(cases):
        got = rig.run(spec)
        want = parse(spec, mutation, rig)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={spec!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()