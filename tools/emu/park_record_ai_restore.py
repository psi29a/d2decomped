# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x541e20 park record AI restore of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python park_record_ai_restore.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00541e20

`FUN_00541e20` (439 bytes, 0x541e20..0x541fd3) takes the unit in `ESI`, the
park record in `EBX` and one stack word, and returns with `RET 4`:

    00541e24  MOV ECX,[0x00744304]        ; the class table holder
    00541e2b  MOV EDI,[ESI + 0x4]         ; the unit's class id
    00541e33  JL  0x541e4d                ; outside the table: the record is 0
    00541e3f  IMUL EAX,EAX,0x1a8
    00541e45  ADD EAX,[ECX + 0xa78]       ; the class record
    00541e4f  MOVZX EAX,byte ptr [EAX + 0xd]   ; its monstats byte (address 0xd when the record is 0)
    00541e53  TEST dword ptr [0x006ce26c],EAX  ; ... against three masks, in this order
    00541e5b  TEST dword ptr [0x006ce268],EAX
    00541e63  TEST dword ptr [0x006ce270],EAX
    00541e6b  MOV ECX,[EBP + 0x8]         ; the stack word, to the command fetch
    00541e6e  PUSH 0x0
    00541e70  PUSH 0xa                    ; AI command 10
    00541e74  CALL 0x0058efa0             ; the command record, or 0
    00541e80  MOV [EAX + 0xc],ECX         ; the record's arguments go back ...
    00541e86  MOV [EAX + 0x10],EDX
    00541e89  MOV dword ptr [EAX + 0x14],0     ; ... and this command's slot is cleared
    00541e90  PUSH ESI
    00541e91  LEA EDX,[EBX + 0x24]
    00541e94  CALL 0x0058f000             ; the control's field address, or 0
    00541e99  CMP dword ptr [EDX],0x0     ; ... and the record's word is not tested for a field
    00541e9e  MOV EDX,EAX
    00541ea0  MOV ECX,EDX                 ; thiscall: source the record's word ...
    00541ea2  CALL 0x00666120             ; ... target the field, and the source is cleared
    00541eaa  CMP EDI,0x10b               ; classes 0x10b and 0xf3 ...
    00541eb2  CMP EDI,0xf3
    00541eba  TEST dword ptr [EBX + 0x18],0x800   ; ... or a boss-6 unique
    00541ec3  CMP word ptr [EBX + 0x3c],0x6
    00541eca  CMP dword ptr [EBX + 0x4c],0x0      ; either argument not 0 ...
    00541ed0  CMP dword ptr [EBX + 0x50],0x0
    00541edf  CALL 0x0058efa0             ; command 10 again, its slot left alone here
    00541ef6  CMP dword ptr [ESI],0x1     ; a monster: its class record names a base id
    00541f20  MOVSX ECX,word ptr [EAX + 0x2]
    00541f30  CMP ECX,0x44                ; base 0x44 -> scratch index 3
    00541f3e  CMP ECX,0x21f               ; base 0x21f -> scratch index 1
    00541f51  CALL 0x0058ec00             ; the word put back
    00541f56  CMP EDI,0x138               ; class 0x138 writes two bytes ...
    00541f6d  MOV byte ptr [EAX + 0xe],CL
    00541f7c  MOV byte ptr [EAX + 0xf],CL
    00541f81  CMP EDI,0x137               ; class 0x137 writes the first only
    00541f9b  MOV EDX,[EBX + 0x4c]
    00541f9e  CMP EDX,[0x007314c0]        ; the super-unique word
    00541fac  TEST dword ptr [EBX + 0x50],EAX     ; bit [0x7314c4] -> unit flag 0x4000000
    00541fc1  TEST dword ptr [EBX + 0x50],ECX     ; bit [0x7314c8] -> unit flag 0x20000

So the restore mirrors `FUN_00541fe0` (park_record_ai_save.py): the monstats
byte decides whether command 10 takes the record's arguments, and they come back
with no zero test on either; the record's list word moves into the AI control
field; classes `0x10b` and `0xf3`, or a boss-6 unique, ask for command 10 once
more when an argument is not 0, leaving that command's slot alone; a monster
whose class record names base `0x44` or `0x21f` puts its stored argument back
into the AI control scratch (`FUN_0058ec00`, index 3 or 1, and only for type 1);
classes `0x138` and `0x137` write the record's low byte into the monster data at
`+0xe`, and `+0xf` as well for `0x138`; and when the record's first argument
still holds `[0x7314c0]`, bits of its second argument raise unit flags
`0x4000000` and `0x20000`. The record itself is only read.

Where this differs from the save half: the first command fetch copies whatever
the two arguments hold, while the save copies them only when the first is not 0,
and it clears the command's `+0x14` where the second fetch leaves it. And the
list move runs on the strength of the record's word alone, so a unit whose
control field answers 0 has that write go through address 0.

The oracle maps the first page and zeroes it, so those accesses land there
instead of faulting; whether game.exe's loader maps it was not traced. It also
lays the class table out with `CLASS_COUNT` records, fewer than some of the class
ids this function compares against, so the base id leg's own bounds check has
something to reject.

names.tsv gives `FUN_0058f000` as `ai_control_field_38_address` (control + 0x38,
or 0 for a unit that is not a monster or has no data) and its row for
`FUN_0058ec50` covers the getter this pairs with. `FUN_0058efa0` takes the game
in ECX, the unit in EDX and two stack words (`RET 8`) and answers the AI command
record whose arguments sit at +0xc and +0x10; `FUN_00666120` moves the dword at
[ECX] into [EDX] and clears [ECX]; `FUN_0058ec00` puts a word back into the AI
control (`RET 4`, one stack word), index 1 to 3 choosing +0x14, +0x18 or +0x1c.
collision.md:5358 documents this function as the restore half of parking a
monster, next to its save and its only caller `FUN_005424f0`, which pushes its
EDI at 0x542871.

## The oracle

The four dependencies are hooked with their own stack word counts, the list move
included, so its read, write and clear are all observable. The class table holder
`0x744304` points at a block this oracle lays out; the three monstats masks and
the super-unique word with its two bits are read from the image and required to
hold what the model uses. Every command fetch answers with its own
block, which keeps the two legs apart. The observables are the ordered calls,
both command blocks' three words, the record's list word, the two control words,
the unit flags, the two monster data bytes and the three words a command record
that answered 0 would have taken. `--mutation-check` plants one defect at a time
in the model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX)

import emu

FUNC = 0x541E20
NAME = "park_record_ai_restore"
STOCK = bytes.fromhex("558BEC51")                  # push ebp; mov ebp,esp; push ecx
AI_FIND = 0x58EFA0                                 # the command record, ret 8
AI_FIELD = 0x58F000                                # ai_control_field_38_address, ret 4
AI_MOVE = 0x666120                                 # the list move, plain ret
SCRATCH_SET = 0x58EC00                             # the word put back, ret 4
TABLE_HOLDER = 0x744304                            # the class table holder
TABLE_BASE = 0xA78                                 # the record array
TABLE_COUNT = 0xA80                                # the record count
CLASS_RECORD = 0x1A8
CLASS_COUNT = 0x140                                # this oracle's layout, below the ids it compares
MONSTATS_BYTE = 0xD                                # the class record's byte
CLASS_HEAD_WORD = 0x0                              # ... and a word at its start this function never reads
BASE_WORD = 0x2                                    # its base id
MASKS = (0x6CE26C, 0x6CE268, 0x6CE270)             # tested in this order; game.exe holds 2, 1 and 4
MASK_VALUES = (0x2, 0x1, 0x4)
COMMAND = 0xA
COMMAND_ARGS = 0xC                                 # a command record's argument pair
SUPER_AT = 0x7314C0                                # game.exe holds the super-unique word there
SUPER_WORD = 0xDEADDEAD                            # ... and it is what a restored record holds
SUPER_BIT_AT = 0x7314C4                            # game.exe holds one bit each at these two
UNIQUE_BIT_AT = 0x7314C8
SUPER_BIT = 1                                      # the word's bit raises FLAG_SUPER
UNIQUE_BIT = 2                                     # ... and the other raises FLAG_UNIQUE
FLAG_SUPER = 0x4000000                             # the unit flag the first raises
FLAG_UNIQUE = 0x20000                              # ... the one the second raises
UNIT_TYPE = 0x0                                    # a monster is type 1
UNIT_CLASS = 0x4                                   # its class id
UNIT_DATA = 0x14                                   # its monster data
UNIT_FLAGS = 0xC4                                  # its flag word
RECORD_LIST = 0x24                                 # the record's map-AI list word
RECORD_TYPE_FLAGS = 0x18                           # the record's type flags
RECORD_BOSS = 0x3C                                 # ... and the boss number, a word
RECORD_ARG_LOW = 0x4C
RECORD_ARG_HIGH = 0x50
BASE_ONE = 0x44                                    # scratch index 3
BASE_TWO = 0x21F                                   # scratch index 1
INDEX_ONE = 3
INDEX_TWO = 1
CLASS_SUPER = 0x10B
CLASS_ELITE = 0xF3
CLASS_MONSTER_A = 0x138                            # writes +0xe and +0xf
CLASS_MONSTER_B = 0x137                            # writes +0xe only
MONSTER_FIRST = 0xE
MONSTER_SECOND = 0xF
FIRST_PLANTED = (0x11111111, 0x22222222, 0xAABBCCCD)   # a command block before the run
SECOND_PLANTED = (0x33333333, 0x44444444, 0xCCCDCCCE)
HEAD_PLANTED = 0x77                                # the class record's word at +0
MONSTER_PLANTED = (0x1A, 0x2B)                     # the monster data's two bytes
FIRST_COMMAND = "first"
SECOND_COMMAND = "second"
NO_COMMAND = None                                  # a fetch that answers nothing
CALL_LIMIT = 200000
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def _u32(value):
    return value & 0xFFFFFFFF


def _s16(value):
    value &= 0xFFFF
    return value - 0x10000 if value >= 0x8000 else value


class CaseFailure(Exception):
    """One case that does not match the model."""


def check(condition, why):
    """Raise when something this oracle reads from the image is not what it reads."""
    if not condition:
        raise CaseFailure(why)


class Rig:
    """One emulator for many runs; the helpers are the oracle's and the body
    runs as game.exe wrote it."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.answers = []
        self.control_answer = 0
        self.unit = machine.alloc(0x200)
        self.record = machine.alloc(0x80)
        self.monster = machine.alloc(0x40)
        self.control = machine.alloc(0x20)
        self.command_first = machine.alloc(0x40)
        self.command_second = machine.alloc(0x40)
        self.table = machine.alloc(0xA88 + CLASS_RECORD * CLASS_COUNT)
        self.records = self.table + 0xA88
        # the first page, so an out-of-table class id and a null field address read
        # and write there instead of faulting
        machine.mu.mem_map(0, 0x1000)
        head = bytes(machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise CaseFailure(f"FUN_{FUNC:08x} does not open with the {head.hex()} this oracle reads")
        machine.w32(TABLE_HOLDER, self.table)
        machine.w32(self.table + TABLE_BASE, self.records)
        machine.w32(self.table + TABLE_COUNT, CLASS_COUNT)
        for address, value in zip(MASKS, MASK_VALUES, strict=True):
            check(machine.r32(address) == _u32(value), f"{address:#x} does not hold the mask {value:#x}")
        check(machine.r32(SUPER_AT) == SUPER_WORD, f"{SUPER_AT:#x} is not the super-unique word")
        check(machine.r32(SUPER_BIT_AT) == SUPER_BIT and machine.r32(UNIQUE_BIT_AT) == UNIQUE_BIT,
              "the two unique bits are not where this oracle reads them")

    def install(self):
        machine = self.machine
        machine.hook(AI_FIND, self.on_find, 2)
        machine.hook(AI_FIELD, self.on_field, 1)
        machine.hook(AI_MOVE, self.on_move, 0)
        machine.hook(SCRATCH_SET, self.on_scratch_set, 1)

    # ---- the hooks ------------------------------------------------------
    def on_find(self, event):
        self.events.append(("find", _u32(event.mu.reg_read(UC_X86_REG_ECX)),
                            _u32(event.mu.reg_read(UC_X86_REG_EDX)),
                            _u32(event.arg(0)), _u32(event.arg(1))))
        return self.answers.pop(0) if self.answers else 0

    def on_field(self, event):
        self.events.append(("field", _u32(event.arg(0))))
        return self.control_answer

    def on_move(self, event):
        source = _u32(event.mu.reg_read(UC_X86_REG_ECX))
        target = _u32(event.mu.reg_read(UC_X86_REG_EDX))
        self.events.append(("move", source, target))
        value = self.machine.r32(source)
        self.machine.w32(target, value)
        self.machine.w32(source, 0)
        return value

    def on_scratch_set(self, event):
        self.events.append(("scratch_set", _u32(event.mu.reg_read(UC_X86_REG_ECX)),
                            _u32(event.mu.reg_read(UC_X86_REG_EDX)), _u32(event.arg(0))))
        return 0

    # ---- one case -------------------------------------------------------
    def plant(self, cfg):
        machine = self.machine
        machine.mu.mem_write(self.unit, b"\0" * 0x200)
        machine.mu.mem_write(self.record, b"\0" * 0x80)
        machine.mu.mem_write(self.monster, b"\0" * 0x40)
        machine.mu.mem_write(self.control, struct.pack("<II", _u32(cfg["control_word"]),
                                                       _u32(cfg["control_neighbour"])))
        for command, planted in ((self.command_first, FIRST_PLANTED), (self.command_second, SECOND_PLANTED)):
            machine.mu.mem_write(command, b"\0" * 0x40)
            for offset, value in enumerate(planted):
                machine.w32(command + COMMAND_ARGS + 4 * offset, value)
        machine.w32(self.unit + UNIT_TYPE, _u32(cfg["type"]))
        machine.w32(self.unit + UNIT_CLASS, _u32(cfg["klass"]))
        machine.w32(self.unit + UNIT_DATA, _u32(cfg["data"]))
        machine.w32(self.unit + UNIT_FLAGS, _u32(cfg["flags"]))
        machine.w32(self.record + RECORD_LIST, _u32(cfg["list_word"]))
        machine.w32(self.record + RECORD_LIST + 4, _u32(cfg["list_neighbour"]))
        machine.w32(self.record + RECORD_TYPE_FLAGS, _u32(cfg["type_flags"]))
        machine.mu.mem_write(self.record + RECORD_BOSS,
                             struct.pack("<HH", _u32(cfg["boss"]) & 0xFFFF, _u32(cfg["boss_neighbour"])))
        machine.w32(self.record + RECORD_ARG_LOW, _u32(cfg["arg_low"]))
        machine.w32(self.record + RECORD_ARG_HIGH, _u32(cfg["arg_high"]))
        machine.mu.mem_write(self.monster + MONSTER_FIRST, struct.pack("<BB", *MONSTER_PLANTED))
        if 0 <= cfg["klass"] < CLASS_COUNT:
            at = self.records + _u32(cfg["klass"]) * CLASS_RECORD
            machine.mu.mem_write(at, struct.pack("<HH", HEAD_PLANTED, _s16(cfg["base_word"]) & 0xFFFF))
            machine.w32(at + MONSTATS_BYTE, cfg["monstats"])

    def run(self, cfg):
        """The events and every word the run can leave behind."""
        machine = self.machine
        self.events = []
        self.control_answer = _u32(cfg["field_answer"])
        self.answers = list(cfg["command_answers"])
        self.plant(cfg)
        machine.call(FUNC, _u32(cfg["game"]), regs={"esi": cfg["unit"], "ebx": cfg["record"]},
                     limit=CALL_LIMIT)
        return {"events": tuple(self.events),
                "commands": (self.command_of(self.command_first), self.command_of(self.command_second)),
                "list": machine.r32(_u32(cfg["record"]) + RECORD_LIST),
                "control": tuple(machine.r32(_u32(cfg["control"]) + 4 * offset) for offset in range(2)),
                "flags": machine.r32(_u32(cfg["unit"]) + UNIT_FLAGS),
                "monster": tuple(machine.r32(_u32(self.monster) + MONSTER_FIRST + offset) & 0xFF
                                 for offset in range(2)),
                "null": tuple(machine.r32(COMMAND_ARGS + 4 * offset) for offset in range(3))}

    def command_of(self, address):
        return tuple(self.machine.r32(address + COMMAND_ARGS + 4 * offset) for offset in range(3))


def build(rig, seed, **overrides):
    """A case: the unit and its class record, the record's arguments and what the
    dependencies answer."""
    rng = random.Random(seed)
    cfg = {"seed": seed}
    cfg.update(overrides)
    cfg.setdefault("unit", rig.unit)
    cfg.setdefault("record", rig.record)
    cfg.setdefault("game", emu.HEAP + 0x4000)
    cfg.setdefault("control", rig.control)          # the block the control words are read from
    cfg.setdefault("field_answer", rig.control)      # what the field getter answers with
    cfg.setdefault("block_of", {rig.command_first: 0, rig.command_second: 1})
    cfg.setdefault("command_answers", (rig.command_first, rig.command_second))
    cfg.setdefault("data", rig.monster)
    cfg.setdefault("klass", rng.choice((0x20, CLASS_SUPER, CLASS_ELITE, CLASS_MONSTER_A,
                                        CLASS_MONSTER_B, BASE_TWO)))
    cfg.setdefault("type", rng.choice((0, 1, 1)))
    cfg.setdefault("flags", rng.getrandbits(32))
    cfg.setdefault("monstats", rng.choice((0x0, 0x1, 0x2, 0x4, 0x6)))
    cfg.setdefault("base_word", rng.choice((0x20, BASE_ONE, BASE_TWO, 0x300, -1)))
    cfg.setdefault("arg_low", rng.choice((0, SUPER_WORD, rng.getrandbits(32))))
    cfg.setdefault("arg_high", rng.choice((0, 1, 2, 3, rng.getrandbits(32))))
    cfg.setdefault("type_flags", rng.choice((0x0, 0x400, 0x800, 0x800 | rng.getrandbits(8))))
    cfg.setdefault("boss", rng.choice((0, 5, 6, 7)))
    cfg.setdefault("boss_neighbour", rng.choice((0, 0xFFFF)))
    cfg.setdefault("list_word", rng.choice((0, rng.getrandbits(32))))
    cfg.setdefault("list_neighbour", rng.getrandbits(32))
    cfg.setdefault("control_word", rng.getrandbits(32))
    cfg.setdefault("control_neighbour", rng.getrandbits(32))
    return cfg


def command_answers(rig, names):
    """The addresses a case's command fetches answer with, by block name."""
    blocks = {FIRST_COMMAND: rig.command_first, SECOND_COMMAND: rig.command_second, NO_COMMAND: 0}
    return tuple(blocks[name] for name in names)


def model(cfg, claim=None):
    """The events and the words the run should leave; a claim plants one wrong
    rule the real code has to break."""
    unit = _u32(cfg["unit"])
    record = _u32(cfg["record"])
    game = _u32(cfg["game"])
    klass = _u32(cfg["klass"])
    arg_low, arg_high = cfg["arg_low"], cfg["arg_high"]
    events = []
    moved = False
    asked = [0]
    blocks = [list(FIRST_PLANTED), list(SECOND_PLANTED)]
    null_words = [0, 0, 0]

    def next_answer():
        """The address the next command fetch answers with; a fetch past the planted
        ones gets nothing."""
        index = asked[0]
        asked[0] += 1
        return cfg["command_answers"][index] if index < len(cfg["command_answers"]) else NO_COMMAND

    def restore(answer, clears_slot):
        """One command fetch: the record's arguments go into its block."""
        events.append(("find", game, unit,
                       COMMAND + 1 if claim == "command_id_wrong" else COMMAND,
                       1 if claim == "command_extra_word" else 0))
        low, high = (arg_high, arg_low) if claim == "command_args_swapped" else (arg_low, arg_high)
        if not answer:
            if claim == "command_null_assumed":
                null_words[0], null_words[1] = _u32(low), _u32(high)
                if clears_slot:
                    null_words[2] = 0
            return
        block = blocks[cfg["block_of"][answer]]
        block[0], block[1] = _u32(low), _u32(high)
        if clears_slot or claim == "second_leg_slot_cleared":
            block[2] = 0

    inside = 0 <= klass < CLASS_COUNT
    monstats = cfg["monstats"] if inside else 0
    values = MASK_VALUES
    if claim == "first_mask_dropped":
        values = MASK_VALUES[1:]
    elif claim == "second_mask_dropped":
        values = (MASK_VALUES[0],) + MASK_VALUES[2:]
    elif claim == "third_mask_dropped":
        values = MASK_VALUES[:2]
    elif claim == "mask_value_wrong":
        values = tuple(value << 1 for value in MASK_VALUES)
    if any(monstats & value for value in values) and claim != "command_leg_dropped":
        if not (arg_low == 0 and claim == "first_zero_test_added"):
            restore(next_answer(), True)
        events.append(("field", record if claim == "field_argument_wrong" else unit))
        if cfg["list_word"] or claim == "move_null_test_dropped":
            moved = True
            moved_from = _u32(cfg["list_neighbour"]) if claim == "move_source_wrong" else _u32(cfg["list_word"])
            source = record + (RECORD_LIST + 4 if claim == "move_source_wrong" else RECORD_LIST)
            target = _u32(cfg["field_answer"]) + (4 if claim == "move_target_wrong" else 0)
            events.append(("move", source, target))

    leg = klass in (CLASS_SUPER, CLASS_ELITE) and claim != "class_leg_dropped"
    boss = 5 if claim == "boss_number_wrong" else cfg["boss"]
    if not leg:
        flag_mask = 0x400 if claim == "type_flag_mask_wrong" else 0x800
        leg = bool(cfg["type_flags"] & flag_mask) and (boss == 6 or claim == "boss_always")
    if leg and (arg_low or arg_high or claim == "second_zero_test_added"):
        restore(next_answer(), False)

    if cfg["type"] == 1 or claim == "unit_type_dropped":
        unchecked = claim == "bounds_test_dropped"
        if not inside:
            base = klass if unchecked else -1          # the code keeps the class id when it takes that branch
        else:
            base = _s16(HEAD_PLANTED if claim == "base_head_word_wrong" else cfg["base_word"])
            if not 0 <= base < CLASS_COUNT and not unchecked:
                base = -1
        if (unchecked or 0 <= base < CLASS_COUNT) and base in (BASE_ONE, BASE_TWO):
            index = INDEX_ONE if base == BASE_ONE else INDEX_TWO
            if claim == "base_index_swapped":
                index = INDEX_TWO if base == BASE_ONE else INDEX_ONE
            value = _u32(arg_high) if claim == "scratch_value_wrong" else _u32(arg_low)
            events.append(("scratch_set", unit, index, value))

    monster_words = list(MONSTER_PLANTED)
    if klass in (CLASS_MONSTER_A, CLASS_MONSTER_B):
        writes_two = klass == CLASS_MONSTER_A or claim in ("monster_second_byte_added",
                                                           "both_classes_two_bytes")
        usable_type = cfg["type"] == 1 or claim == "unit_type_dropped"
        usable_data = _u32(cfg["data"]) != 0 or claim == "data_test_dropped"
        if usable_type and usable_data and claim != "monster_leg_dropped":
            value = _u32(arg_low) & 0xFF
            if claim != "monster_first_byte_dropped":
                monster_words[0] = value
            if writes_two:
                monster_words[1] = value

    flags = _u32(cfg["flags"])
    word = 0xDEADDEAE if claim == "super_word_wrong" else SUPER_WORD
    if _u32(arg_low) == word and claim != "super_gate_dropped":
        high = arg_high
        second_mask = SUPER_BIT if claim == "second_bit_mask_wrong" else UNIQUE_BIT
        if high & (0 if claim == "first_bit_dropped" else SUPER_BIT):
            flags |= FLAG_SUPER
        if high & (0 if claim == "second_bit_dropped" else second_mask):
            flags |= FLAG_UNIQUE
        if claim == "flags_replaced":
            flags = int(bool(high & SUPER_BIT)) * FLAG_SUPER + int(bool(high & UNIQUE_BIT)) * FLAG_UNIQUE

    control_words = [_u32(cfg["control_word"]), _u32(cfg["control_neighbour"])]
    target = _u32(cfg["field_answer"]) + (4 if claim == "move_target_wrong" else 0)
    if moved and target - _u32(cfg["control"]) in (0, 4):
        control_words[(target - _u32(cfg["control"])) // 4] = moved_from

    return {"events": events,
            "commands": (tuple(blocks[0]), tuple(blocks[1])),
            "list": 0 if moved and claim != "move_source_wrong" else _u32(cfg["list_word"]),
            "control": tuple(control_words),
            "flags": flags,
            "monster": tuple(monster_words),
            "null": tuple(null_words)}


NAMED_CASES = (
    ("a class none of the masks touches",
     dict(klass=CLASS_MONSTER_B, type=1, monster=True, monstats=0, base_word=0x20, flags=0,
          arg_low=0x2468ACE0, arg_high=0, type_flags=0, boss=0, list_word=0x77777777)),
    ("the first mask alone",
     dict(klass=0x20, type=1, monster=True, monstats=MASK_VALUES[0], base_word=0x20, flags=0,
          arg_low=0x2468ACE0, arg_high=0x11111111, type_flags=0, boss=0, list_word=0x77777777,
          commands=(FIRST_COMMAND,))),
    ("the second mask alone",
     dict(klass=0x20, type=1, monster=True, monstats=MASK_VALUES[1], base_word=0x20, flags=0,
          arg_low=0x2468ACE0, arg_high=0x11111111, type_flags=0, boss=0, list_word=0x77777777,
          commands=(FIRST_COMMAND,))),
    ("the third mask alone",
     dict(klass=0x20, type=1, monster=True, monstats=MASK_VALUES[2], base_word=0x20, flags=0,
          arg_low=0x2468ACE0, arg_high=0x11111111, type_flags=0, boss=0, list_word=0x77777777,
          commands=(FIRST_COMMAND,))),
    ("a command that answers nothing",
     dict(klass=0x20, type=1, monster=True, monstats=MASK_VALUES[0], base_word=0x20, flags=0,
          arg_low=0x2468ACE0, arg_high=0x11111111, type_flags=0, boss=0, list_word=0x77777777,
          commands=(NO_COMMAND,))),
    ("a control field that answers nothing",
     dict(klass=0x20, type=1, monster=True, monstats=MASK_VALUES[0], base_word=0x20, flags=0,
          field=0, arg_low=0x2468ACE0, arg_high=0x11111111, type_flags=0, boss=0,
          list_word=0x77777777, commands=(FIRST_COMMAND,))),
    ("a record with no list word",
     dict(klass=0x20, type=1, monster=True, monstats=MASK_VALUES[0], base_word=0x20, flags=0,
          arg_low=0x2468ACE0, arg_high=0x11111111, type_flags=0, boss=0, list_word=0,
          commands=(FIRST_COMMAND,))),
    ("the first mask with an empty argument",
     dict(klass=0x20, type=1, monster=True, monstats=MASK_VALUES[0], base_word=0x20, flags=0,
          arg_low=0, arg_high=0x11111111, type_flags=0, boss=0, list_word=0x77777777,
          commands=(FIRST_COMMAND,))),
    ("class 0x10b with one argument",
     dict(klass=CLASS_SUPER, type=1, monster=True, monstats=0, base_word=0x20, flags=0,
          arg_low=0, arg_high=0x33333333, type_flags=0, boss=0, list_word=0x77777777)),
    ("class 0x10b with no arguments",
     dict(klass=CLASS_SUPER, type=1, monster=True, monstats=0, base_word=0x20, flags=0,
          arg_low=0, arg_high=0, type_flags=0, boss=0, list_word=0x77777777)),
    ("a boss six unique",
     dict(klass=0x20, type=1, monster=True, monstats=0, base_word=0x20, flags=0,
          arg_low=0x33333333, arg_high=0x44444444, type_flags=0x800, boss=6, list_word=0x77777777,
          commands=(FIRST_COMMAND,))),
    ("boss five under the same flag",
     dict(klass=0x20, type=1, monster=True, monstats=0, base_word=0x20, flags=0,
          arg_low=0x33333333, arg_high=0x44444444, type_flags=0x800, boss=5, list_word=0x77777777)),
    ("boss six under another flag",
     dict(klass=0x20, type=1, monster=True, monstats=0, base_word=0x20, flags=0,
          arg_low=0x33333333, arg_high=0x44444444, type_flags=0x400, boss=6, list_word=0x77777777)),
    ("base 0x44",
     dict(klass=0x20, type=1, monster=True, monstats=0, base_word=BASE_ONE, flags=0,
          arg_low=0x55555555, arg_high=0x66666666, type_flags=0, boss=0, list_word=0)),
    ("base 0x21f",
     dict(klass=0x20, type=1, monster=True, monstats=0, base_word=BASE_TWO, flags=0,
          arg_low=0x55555555, arg_high=0x66666666, type_flags=0, boss=0, list_word=0)),
    ("a base id the table does not name",
     dict(klass=0x20, type=1, monster=True, monstats=0, base_word=0x300, flags=0,
          arg_low=0x55555555, arg_high=0x66666666, type_flags=0, boss=0, list_word=0)),
    ("a class id outside the table",
     dict(klass=BASE_TWO, type=1, monster=True, monstats=0, base_word=0x20, flags=0,
          arg_low=0x55555555, arg_high=0x66666666, type_flags=0, boss=0, list_word=0)),
    ("a player with a monster's record",
     dict(klass=CLASS_MONSTER_A, type=0, monster=True, monstats=0, base_word=BASE_ONE, flags=0,
          arg_low=0x55555555, arg_high=0x66666666, type_flags=0, boss=0, list_word=0)),
    ("no monster data",
     dict(klass=CLASS_MONSTER_A, type=1, monster=False, monstats=0, base_word=BASE_ONE, flags=0,
          arg_low=0x55555555, arg_high=0x66666666, type_flags=0, boss=0, list_word=0)),
    ("class 0x137",
     dict(klass=CLASS_MONSTER_B, type=1, monster=True, monstats=0, base_word=0x20, flags=0,
          arg_low=0xDEADDE01, arg_high=0, type_flags=0, boss=0, list_word=0)),
    ("class 0x138",
     dict(klass=CLASS_MONSTER_A, type=1, monster=True, monstats=0, base_word=0x20, flags=0,
          arg_low=0xDEADDE01, arg_high=0, type_flags=0, boss=0, list_word=0)),
    ("the super-unique word with both bits",
     dict(klass=0x20, type=0, monster=False, monstats=0, base_word=0x20, flags=0x8,
          arg_low=SUPER_WORD, arg_high=3, type_flags=0, boss=0, list_word=0)),
    ("the super-unique word with one bit",
     dict(klass=0x20, type=0, monster=False, monstats=0, base_word=0x20, flags=0,
          arg_low=SUPER_WORD, arg_high=SUPER_BIT, type_flags=0, boss=0, list_word=0)),
    ("the super-unique word with the other bit",
     dict(klass=0x20, type=0, monster=False, monstats=0, base_word=0x20, flags=0,
          arg_low=SUPER_WORD, arg_high=UNIQUE_BIT, type_flags=0, boss=0, list_word=0)),
    ("a word beside the super-unique one",
     dict(klass=0x20, type=0, monster=False, monstats=0, base_word=0x20, flags=0x8,
          arg_low=SUPER_WORD + 1, arg_high=3, type_flags=0, boss=0, list_word=0)),
)


def fixups(rig, overrides):
    """The NAMED_CASES spellings the builder takes: `monster` names the monster
    data pointer and `commands` the addresses the command fetches answer with."""
    out = dict(overrides)
    if "monster" in out:
        out["data"] = rig.monster if out.pop("monster") else 0
    if "field" in out:
        out["field_answer"] = out.pop("field")
    if "commands" in out:
        out["command_answers"] = command_answers(rig, out.pop("commands"))
    return out


def _readable(item):
    """An address reads the same way on both sides of a comparison."""
    return f"{item:#x}" if isinstance(item, int) and item >= emu.HEAP else item


def _shown(value):
    if isinstance(value, (list, tuple)):
        return tuple(_readable(item) for item in value)
    return _readable(value)


def verify(rig, cfg, claim=None):
    """One case against the model."""
    wanted = model(cfg, claim)
    got = rig.run(cfg)
    for label in ("events", "commands", "control", "monster", "null"):
        if _shown(got[label]) != _shown(wanted[label]):
            raise CaseFailure(f"{label} is {_shown(got[label])}, want {_shown(wanted[label])}")
    if got["list"] != wanted["list"]:
        raise CaseFailure(f"the record's list word is {got['list']:#x}, want {wanted['list']:#x}")
    if got["flags"] != wanted["flags"]:
        raise CaseFailure(f"the unit flags are {got['flags']:#x}, want {wanted['flags']:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, overrides in NAMED_CASES:
        cfg = build(rig, args.seed + made, **fixups(rig, overrides))
        try:
            verify(rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"named case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(rig, args.seed + made)
        try:
            verify(rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("first_mask_dropped", "second_mask_dropped", "third_mask_dropped",
                  "mask_value_wrong", "command_leg_dropped", "command_id_wrong",
                  "command_extra_word", "command_null_assumed", "command_args_swapped",
                  "first_zero_test_added", "class_leg_dropped", "boss_number_wrong",
                  "boss_always", "type_flag_mask_wrong", "second_zero_test_added",
                  "second_leg_slot_cleared", "field_argument_wrong", "move_null_test_dropped",
                  "move_source_wrong", "move_target_wrong", "unit_type_dropped",
                  "base_head_word_wrong", "bounds_test_dropped", "base_index_swapped",
                  "scratch_value_wrong", "monster_leg_dropped", "data_test_dropped",
                  "monster_first_byte_dropped", "monster_second_byte_added",
                  "both_classes_two_bytes", "super_word_wrong", "super_gate_dropped",
                  "first_bit_dropped", "second_bit_dropped", "second_bit_mask_wrong",
                  "flags_replaced")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(NAMED_CASES):
                cfg = build(rig, args.seed + 900000 + index, **fixups(rig, overrides))
                try:
                    verify(rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 80:
                cfg = build(rig, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()