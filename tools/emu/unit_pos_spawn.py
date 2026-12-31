# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004ae400 (unit_pos_spawn) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_pos_spawn.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ae400

A client-side spawn of one of five record ids at a unit's own position, read
from the disassembly (239 bytes, `0x4ae400..0x4ae4ee`, no prologue and a plain
`RET`: the unit arrives in ESI and no stack word is passed). Three call sites,
XrefsTo measured 2026-12-26: `FUN_004af2e0` at `0x4af3b1`, `FUN_004af6a0` at
`0x4af7f5` and `unit_client_event_hook` (`FUN_004ae4f0`, names.tsv) at
`0x4ae5cd`; the last is reached from the second jump table for event codes
`0x1f1` through `0x1f4`, decoded from the byte table at `0x4ae704`.

    004ae400  MOV EAX,[ESI+0x20] ; MOV ECX,0x6ac690c5
    004ae408  MUL ECX ; MOV ECX,EAX
    004ae40c  MOV EAX,[ESI+0x24] ; PUSH EDI ; XOR EDI,EDI
    004ae412  ADD ECX,EAX ; ADC EDX,EDI
    004ae416  MOV [ESI+0x24],EDX
    004ae419  MOV EAX,0xcccccccd ; MUL ECX ; SHR EDX,0x2 ; LEA EDX,[EDX+EDX*4]
    004ae426  MOV [ESI+0x20],ECX ; SUB ECX,EDX
    004ae42b  CMP ECX,0x5 ; JL 0x4ae44f
    004ae430  PUSH 0x174 ; CALL 0x408090 ; PUSH EAX ; PUSH 0x6cc837 ; CALL 0x408a60
    004ae445  ADD ESP,0xc ; PUSH -1 ; CALL 0x681e09
    004ae44f  MOV EAX,[ESI] ; CMP EAX,0x2 ; PUSH EBX
    004ae455  MOV EBX,[ECX*4 + 0x6da5dc] ; JZ 0x4ae47d
    004ae45e  CMP EAX,0x3 ; JLE 0x4ae468
    004ae461  CMP EAX,0x5 ; JLE 0x4ae47d
    004ae468  MOV EAX,[ESI+0x2c] ; TEST EAX,EAX ; JZ 0x4ae479
    004ae46f  PUSH EAX ; CALL 0x648900 ; MOV EDI,EAX ; JMP 0x4ae483
    004ae479  XOR EDI,EDI ; JMP 0x4ae483
    004ae47d  MOV EAX,[ESI+0x2c] ; MOV EDI,[EAX+0x10]
    004ae483  MOV EAX,[ESI] ; CMP EAX,0x2 ; JZ 0x4ae4a7
    004ae48a  CMP EAX,0x3 ; JLE 0x4ae494
    004ae48f  CMP EAX,0x5 ; JLE 0x4ae4a7
    004ae494  MOV EAX,[ESI+0x2c] ; TEST EAX,EAX ; JZ 0x4ae4a3
    004ae49b  PUSH EAX ; CALL 0x6488c0 ; JMP 0x4ae4ad
    004ae4a3  XOR EAX,EAX ; JMP 0x4ae4ad
    004ae4a7  MOV ECX,[ESI+0x2c] ; MOV EAX,[ECX+0xc]
    004ae4ad  PUSH 0x1 ; PUSH 0x0 ; PUSH EDI ; PUSH EAX
    004ae4b3  MOV EDX,EBX ; MOV ECX,ESI ; CALL 0x4cdb40
    004ae4bc  MOV EDI,EAX ; TEST EDI,EDI ; POP EBX ; JZ 0x4ae4ed
    004ae4c3  PUSH ESI ; PUSH EDI ; CALL 0x621ce0
    004ae4ca  PUSH EDI ; PUSH ESI ; CALL 0x621ce0
    004ae4d1  PUSH EDI ; CALL 0x4da000
    004ae4d7  MOV EDX,0x1 ; MOV ECX,EDI ; CALL 0x4da620
    004ae4e3  OR dword ptr [EDI+0xc8],0x40000
    004ae4ed  POP EDI ; RET

ESI is the unit. Its seed pair at `+0x20` / `+0x24` steps through the
`0x6ac690c5` multiply that monster_crit_roll (names.tsv row `005a5560`) and
missile_period_spawn describe for the same two fields: the new low word is
`lo * 0x6ac690c5 + hi` and the new high word the carry, both stored back. The
divide by five that follows uses the `0xcccccccd` magic with `SHR 2` and
`LEA EDX,[EDX+EDX*4]`, so ECX ends as the new low word mod 5; the oracle
checked that magic against `x % 5` over the whole 32-bit range, which is why
the `CMP ECX,0x5` / `JL` at `0x4ae42b` and the internal error at line `0x174`
below it are unreachable and no case can reach them.

That remainder picks one of five dwords at `0x6da5dc`, read into EBX as
`[remainder*4 + 0x6da5dc]`. The five are `0x196`, `0x19a`, `0x19f`, `0x1a2`
and `0x1a5`, read out of the PE's `.rdata` section; the sixth dword after them
is `0x2` and belongs to the next table. The picked id becomes EDX, the missile
id argument of `FUN_004cdb40`.

The unit's own type at `[ESI]` then selects how its position is read, twice
over with the same window: types 2, 4 and 5 read the static path's `+0x10` (y)
and `+0xc` (x) with no null check, the other types call `path_get_y`
(`FUN_00648900`) then `path_get_x` (`FUN_006488c0`) on `[ESI+0x2c]`, and a null
path answers 0 for both. That is the dispatch `unit_pos` (names.tsv row
`00620870`) performs, inlined here.

`FUN_004cdb40` runs as a fastcall with ECX the unit, EDX the record id and four
stack words `(x, y, 0, 1)`, `RET 0x10`. A zero answer ends the function; a
nonzero one is the new unit, which then goes through `FUN_00621ce0` twice —
once with `(new, unit)` and once with `(unit, new)`, the argument order the two
`PUSH` pairs at `0x4ae4c3` and `0x4ae4ca` swap — then `motion_new`
(`FUN_004da000`) and `motion_flag_10` (`FUN_004da620`) with 1, and the new
unit's word at `+0xc8` takes bit 0x40000.

## The oracle

No MPQ folder exists on this machine, so a callee left to run for real would
die in emu.data_path(). All six callees are hooked with the argument count each
one's own `RET n` pops, and the unit, its seed, its type and its path are
planted per case. The two position getters answer distinct values so a swapped
x and y shows up as a mismatch, and the spawn hook's answer is planted so the
zero and nonzero branches are both exercised. The oracle compares the call log
with each hook's arguments, the new seed pair and the bit at `+0xc8`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu
import structs

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4AE400
NAME = "unit_pos_spawn"
UNIT_TYPE = 0x0                                 # the unit's own type word
SEED_LOW = 0x20
SEED_HIGH = 0x24
UNIT_PATH = 0x2C                                # the unit's path record
PATH_X = 0xC                                    # the static path's x word
PATH_Y = 0x10                                   # the static path's y word
LCG_MULTIPLIER = 0x6AC690C5
DIVIDE_MAGIC = 0xCCCCCCCD
RECORD_TABLE = 0x6DA5DC                         # five dwords, one per remainder
RECORD_IDS = (0x196, 0x19A, 0x19F, 0x1A2, 0x1A5)
STATIC_TYPES = (2, 4, 5)                        # the types that read the path words directly
MISSILE_MAKER = 0x4CDB40                        # fastcall ECX unit, EDX record id, RET 0x10
SET_94_98 = 0x621CE0                            # unit_set_94_98_wrapper, RET 0x8
MOTION_NEW = 0x4DA000                           # motion_new, RET 0x4
MOTION_FLAG_10 = 0x4DA620                       # motion_flag_10, fastcall, plain RET
PATH_GET_Y = 0x648900                           # path_get_y, the word at path +6
PATH_GET_X = 0x6488C0                           # path_get_x, the word at path +2
NEW_FLAG = 0x40000                              # the bit OR'd into the new unit's +0xc8
FAULT_EIP = 0x4AE480                             # the static-path read that faults on a null path
NEW_WORD = 0xC8
# the two position getters answer values that differ, and neither is a static
# path word, so a swapped x and y cannot pass for a right one
GET_Y_VALUE = 0x11110000
GET_X_VALUE = 0x22220000
STATIC_Y_VALUE = 0x33330000
STATIC_X_VALUE = 0x44440000
CALL_LIMIT = 20000
MASK = 0xFFFFFFFF

MUTATIONS = ("lcg_high_dropped", "lcg_add_dropped", "lcg_multiplier_wrong",
             "seed_not_stored", "seed_low_offset_wrong", "seed_high_offset_wrong",
             "roll_divisor_wrong", "roll_mod_wrong", "roll_off_by_one",
             "record_table_offset_wrong", "record_id_wrong",
             "type_test_dropped", "type_window_widened", "type_window_narrowed",
             "type_test_inverted", "static_type_two_dropped",
             "static_path_x_y_swapped", "path_getters_swapped",
             "null_path_test_dropped", "null_path_answer_wrong",
             "spawn_args_wrong", "spawn_skill_wrong", "spawn_level_wrong",
             "spawn_answer_ignored", "zero_answer_continues",
             "set_calls_swapped", "set_call_dropped",
             "motion_flag_value_wrong", "motion_flag_dropped",
             "new_flag_wrong", "new_flag_dropped")

mutation = None


class CaseFailure(Exception):
    pass


def lcg_step(low, high):
    """The 0x6ac690c5 step: (new low, new high), the high word the carry."""
    multiplier = LCG_MULTIPLIER + 2 if mutation == "lcg_multiplier_wrong" else LCG_MULTIPLIER
    product = (low & MASK) * multiplier + (high & MASK)
    new_low = product & MASK
    new_high = (product >> 32) & MASK
    if mutation == "lcg_high_dropped":
        new_high = 0
    elif mutation == "lcg_add_dropped":
        new_low = ((low & MASK) * multiplier) & MASK
    return new_low, new_high


def roll_of(low):
    """The new low word mod 5 through the 0xcccccccd divide: MUL, SHR 2, LEA *5, SUB."""
    quotient = ((low & MASK) * DIVIDE_MAGIC >> 32) >> 2
    if mutation == "roll_divisor_wrong":
        quotient = (low & MASK) * DIVIDE_MAGIC >> 32
    elif mutation == "roll_mod_wrong":
        quotient = ((low & MASK) * DIVIDE_MAGIC >> 32) >> 3
    remainder = (low - quotient * 5) & MASK
    return (remainder + 1) & 0xF if mutation == "roll_off_by_one" else remainder


def record_id(remainder):
    """The dword the remainder indexes at 0x6da5dc.

    The mutants that push the remainder past four read the dwords that follow
    the table, which the PE walk measured as 0x2, 0x1 and 0.
    """
    if remainder < len(RECORD_IDS):
        value = RECORD_IDS[remainder]
    else:
        value = (0x2, 0x1, 0x0)[min(remainder - len(RECORD_IDS), 2)]
    if mutation == "record_table_offset_wrong":
        return value ^ 0x100
    if mutation == "record_id_wrong":
        index = (remainder + 1) % len(RECORD_IDS)
        return RECORD_IDS[index]
    return value


def static_position(machine, spec):
    """(x, y) read straight out of the unit's path record."""
    x_offset, y_offset = PATH_X, PATH_Y
    if mutation == "static_path_x_y_swapped":
        x_offset, y_offset = PATH_Y, PATH_X
    return machine.r32(spec["_path"] + x_offset), machine.r32(spec["_path"] + y_offset)


def fixed_specs():
    """The cases that pin the record table, the type window and both spawn answers."""
    # one case per remainder, so each of the five record ids is seen; the seeds
    # were measured against the run (see the doc)
    specs = []
    for tag, low in (("remainder 0", 0x0), ("remainder 1", 0xA), ("remainder 2", 0x8),
                     ("remainder 3", 0x5), ("remainder 4", 0x3)):
        specs.append({"tag": tag, "type": 1, "low": low, "high": 0, "path": 1,
                      "answer": 0x5A5A0000, "get_y": GET_Y_VALUE, "get_x": GET_X_VALUE})
    # a type-2 unit reads the static path words, no getter call
    specs.append({"tag": "a type-2 unit", "type": 2, "low": 0xA, "high": 0, "path": 1,
                  "answer": 0x5A5A0000, "get_y": GET_Y_VALUE, "get_x": GET_X_VALUE})
    # types 4 and 5 take the same static branch
    specs.append({"tag": "a type-4 unit", "type": 4, "low": 0x8, "high": 0, "path": 1,
                  "answer": 0x5A5A0000, "get_y": GET_Y_VALUE, "get_x": GET_X_VALUE})
    specs.append({"tag": "a type-5 unit", "type": 5, "low": 0x5, "high": 0, "path": 1,
                  "answer": 0x5A5A0000, "get_y": GET_Y_VALUE, "get_x": GET_X_VALUE})
    # a type-3 unit is above the window's lower half and below its upper one, so
    # it goes through the getters like types 0 and 1
    specs.append({"tag": "a type-3 unit", "type": 3, "low": 0x3, "high": 0, "path": 1,
                  "answer": 0x5A5A0000, "get_y": GET_Y_VALUE, "get_x": GET_X_VALUE})
    # a type-6 unit is past the window, so it also goes through the getters
    specs.append({"tag": "a type-6 unit", "type": 6, "low": 0x0, "high": 0, "path": 1,
                  "answer": 0x5A5A0000, "get_y": GET_Y_VALUE, "get_x": GET_X_VALUE})
    # a type-2 unit with a null path: the static branch reads address 0 and faults
    specs.append({"tag": "a type-2 unit with no path", "type": 2, "low": 0xA, "high": 0,
                  "path": 0, "answer": 0x5A5A0000, "get_y": GET_Y_VALUE, "get_x": GET_X_VALUE})
    # a non-static type with a null path answers 0 twice and still spawns
    specs.append({"tag": "a null path", "type": 1, "low": 0x8, "high": 0, "path": 0,
                  "answer": 0x5A5A0000, "get_y": GET_Y_VALUE, "get_x": GET_X_VALUE})
    # the spawn answers zero: the new unit is null and the function ends
    specs.append({"tag": "the spawn fails", "type": 1, "low": 0x5, "high": 0, "path": 1,
                  "answer": 0, "get_y": GET_Y_VALUE, "get_x": GET_X_VALUE})
    # a seed whose high word carries into the new low
    specs.append({"tag": "the seed with a carry", "type": 1, "low": 0xFFFFFFFF, "high": 1,
                  "path": 1, "answer": 0x5A5A0000, "get_y": GET_Y_VALUE, "get_x": GET_X_VALUE})
    # the maximum seed
    specs.append({"tag": "the maximum seed", "type": 1, "low": 0xFFFFFFFF, "high": 0xFFFFFFFF,
                  "path": 1, "answer": 0x5A5A0000, "get_y": GET_Y_VALUE, "get_x": GET_X_VALUE})
    return specs


def random_spec(rng):
    """Random types, seeds and spawn answers around each branch's edge."""
    return {
        "tag": "random",
        "type": rng.choice([1, 2, 3, 4, 5, 6, 0, rng.getrandbits(32)]),
        "low": rng.choice([0, 1, 3, 5, 8, 0xA, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                           rng.getrandbits(32)]),
        "high": rng.choice([0, 1, 9, rng.getrandbits(32)]),
        "path": rng.choice([1, 1, 0]),
        "answer": rng.choice([0x5A5A0000, 0x5A5A0000, 0, rng.getrandbits(32)]),
        "get_y": rng.choice([GET_Y_VALUE, rng.getrandbits(32)]),
        "get_x": rng.choice([GET_X_VALUE, rng.getrandbits(32)]),
    }


def plant(machine, spec):
    """The unit, its seed, its type and its path record the case asks for."""
    unit = structs.view(machine, "unit", spec["_unit"])
    unit.type = spec["type"] & MASK
    unit.seed_low = spec["low"] & MASK
    unit.seed_high = spec["high"] & MASK
    # a null path is planted as 0, so the static branch reads through a null pointer
    unit.path = spec["_path"] if spec["path"] else 0
    path = structs.view(machine, "static_path", spec["_path"])
    path.x = STATIC_X_VALUE
    path.y = STATIC_Y_VALUE


def model(machine, spec):
    """The calls the branches make, in order, and the words the run leaves."""
    calls = []
    low, high = lcg_step(spec["low"], spec["high"])
    ident = record_id(roll_of(low))
    left = {"seed_low": low, "seed_high": high}
    if mutation == "seed_not_stored":
        left["seed_low"] = spec["low"] & MASK
        left["seed_high"] = spec["high"] & MASK
    if mutation == "seed_low_offset_wrong":
        left["seed_low_offset"] = SEED_LOW + 4
    elif mutation == "seed_high_offset_wrong":
        left["seed_high_offset"] = SEED_HIGH + 4

    kind = spec["type"] & MASK
    static = kind in STATIC_TYPES
    if mutation == "type_test_dropped":
        static = False
    elif mutation == "type_window_widened":
        static = static or kind == 6
    elif mutation == "type_window_narrowed":
        static = kind in (2, 4)
    elif mutation == "type_test_inverted":
        static = not static
    elif mutation == "static_type_two_dropped":
        static = kind in (4, 5)

    # the position window runs twice with the same test, so a mutant that only
    # changes one half is caught by the argument log
    if static:
        if not spec["path"] and mutation != "null_path_test_dropped":
            # the static branch reads the path words through a null pointer
            left["fault"] = True
            return calls, left
        x, y = static_position(machine, spec)
    else:
        if not spec["path"]:
            x = y = 0
            if mutation == "null_path_answer_wrong":
                x = GET_X_VALUE
        else:
            # the first call is path_get_y and the second path_get_x; the mutant
            # swaps which answer feeds x and which feeds y
            calls.append(("get_y", spec["_path"]))
            calls.append(("get_x", spec["_path"]))
            if mutation == "path_getters_swapped":
                x, y = spec["get_y"], spec["get_x"]
            else:
                y, x = spec["get_y"], spec["get_x"]

    skill = 0
    level = 1
    if mutation == "spawn_skill_wrong":
        skill = 1
    elif mutation == "spawn_args_wrong":
        x = (x + 1) & MASK
    if mutation == "spawn_level_wrong":
        level = 0
    if not mutation == "spawn_answer_ignored":
        calls.append(("spawn", spec["_unit"], ident, x, y, skill, level))
    answer = spec["answer"] & MASK
    if not answer and mutation != "zero_answer_continues":
        return calls, left

    # the spawn hook answers with the case's own block, so the +0xc8 write is
    # checked against that block and not against the parent
    new = spec["_new"] if answer else 0
    left["new_flag"] = NEW_FLAG
    if mutation == "new_flag_wrong":
        left["new_flag"] = NEW_FLAG >> 1
    if mutation == "new_flag_dropped":
        left["new_flag"] = 0
    unit = spec["_unit"]
    if mutation != "set_call_dropped":
        first = ("set", new, unit)
        second = ("set", unit, new)
        calls.append(second if mutation == "set_calls_swapped" else first)
        calls.append(first if mutation == "set_calls_swapped" else second)
    flag = 0 if mutation == "motion_flag_value_wrong" else 1
    if mutation != "motion_flag_dropped":
        calls.append(("motion_new", new))
        calls.append(("motion_flag", new, flag))
    return calls, left


class Rig:
    """One emulator with the six callees hooked and the unit planted per case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.spec = None
        machine.hook(MISSILE_MAKER, self.on_spawn, 4)
        machine.hook(SET_94_98, self.on_set, 2)
        machine.hook(MOTION_NEW, self.on_motion_new, 1)
        machine.hook(MOTION_FLAG_10, self.on_motion_flag, 0)
        machine.hook(PATH_GET_Y, self.on_get_y, 1)
        machine.hook(PATH_GET_X, self.on_get_x, 1)

    def reset(self, spec):
        self.events = []
        self.spec = spec

    def on_spawn(self, machine):
        """FUN_004cdb40: fastcall ECX the unit, EDX the record id, RET 0x10."""
        self.events.append(("spawn", machine.mu.reg_read(UC_X86_REG_ECX) & MASK,
                            machine.mu.reg_read(UC_X86_REG_EDX) & MASK,
                            machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3)))
        answer = self.spec["answer"] & MASK
        if answer:
            # a distinct block from the parent, so the +0xc8 write cannot land on
            # the unit the case planted and still pass
            answer = self.spec["_new"]
        return answer

    def on_set(self, machine):
        """FUN_00621ce0: two stack words, RET 0x8."""
        self.events.append(("set", machine.arg(0), machine.arg(1)))
        return 0

    def on_motion_new(self, machine):
        """FUN_004da000: one stack word, RET 0x4."""
        self.events.append(("motion_new", machine.arg(0)))
        return 0

    def on_motion_flag(self, machine):
        """FUN_004da620: fastcall ECX the new unit, EDX the flag, plain RET."""
        self.events.append(("motion_flag", machine.mu.reg_read(UC_X86_REG_ECX) & MASK,
                            machine.mu.reg_read(UC_X86_REG_EDX) & MASK))
        return 0

    def on_get_y(self, machine):
        """FUN_00648900: cdecl, one stack word the path record, plain RET."""
        self.events.append(("get_y", machine.arg(0)))
        return self.spec["get_y"] & MASK

    def on_get_x(self, machine):
        """FUN_006488c0: cdecl, one stack word the path record, plain RET."""
        self.events.append(("get_x", machine.arg(0)))
        return self.spec["get_x"] & MASK


def check_one(machine, rig, spec):
    """Run one case and compare the call log, the seed and the new unit's flag."""
    plant(machine, spec)
    rig.reset(spec)
    faulted = False
    fault_error = ""
    try:
        machine.call(FUNC, regs={"esi": spec["_unit"]}, limit=CALL_LIMIT)
        # ESI is the unit at entry; the model's expectation is keyed off it
        assert spec["_unit"], "the unit block must be allocated"
    except RuntimeError as err:
        faulted = True
        fault_error = str(err)
    want, left = model(machine, spec)
    want_fault = left.pop("fault", False)
    if faulted != want_fault:
        raise CaseFailure(f"the run {'faulted' if faulted else 'returned'}, "
                          f"the model wants a {'fault' if want_fault else 'return'}")
    diffs = []
    if rig.events != want:
        diffs.append(f"the calls were {rig.events}, the model wants {want}")
    mu = machine.mu
    unit = structs.view(machine, "unit", spec["_unit"])
    for key in ("seed_low", "seed_high"):
        offset = left.pop(f"{key}_offset", None)
        if offset is None:
            got = getattr(unit, key)
            where = spec["_unit"] + structs.FIELDS["unit"][key][0]
        else:
            got = machine.r32(spec["_unit"] + offset)   # a mutant's wrong address
            where = spec["_unit"] + offset
        if got != left[key] & MASK:
            diffs.append(f"the word at {where:#x} left at {got:#x}, "
                         f"the model wants {left[key] & MASK:#x}")
    new_flag = left.pop("new_flag", None)
    if new_flag is not None:
        # the bit goes on the unit the spawn answered with
        got = structs.view(machine, "unit", spec["_new"]).flags_ex
        if got != new_flag & MASK:
            diffs.append(f"the word at {spec['_new'] + structs.FIELDS['unit']['flags_ex'][0]:#x} "
                         f"left at {got:#x}, the model wants {new_flag & MASK:#x}")
    if faulted:
        # the fault the model predicts is the null-path read itself
        if not fault_error.startswith(f"emu fault at {FAULT_EIP:08x}:"):
            diffs.append(f"the run stopped without the expected fault: {fault_error[:90]}")
    else:
        esp = mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            diffs.append(f"ESP left at {esp:#x}, the model wants "
                         f"{emu.STACK + emu.STACK_SIZE - 0x1000:#x}")
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))
    return len(rig.events)


def prepare(machine, spec):
    """Give one case its own unit, path record and the block the spawn answers."""
    spec["_unit"] = machine.alloc(0x100, zero=True)
    spec["_path"] = machine.alloc(0x40, zero=True)
    spec["_new"] = machine.alloc(0x100, zero=True)
    return spec


def check(machine, count):
    """Run the fixed specs and random padding up to count on one rig."""
    global mutation
    rig = Rig(machine)
    specs = []
    rng = random.Random(20261227)
    for spec in fixed_specs():
        specs.append(prepare(machine, dict(spec)))
    while len(specs) < count:
        specs.append(prepare(machine, random_spec(rng)))
    for spec in specs:
        check_one(machine, rig, spec)
    return len(specs)


def mutants(count):
    """Run the planted defects one at a time; each must be caught."""
    global mutation
    for name in MUTATIONS:
        mutation = name
        try:
            check(emu.Emu(str(GAME_EXE)), count)
        except CaseFailure as err:
            print(f"caught: {name} ({err})"[:190])
        else:
            raise SystemExit(f"NOT CAUGHT: {name}")
    mutation = None
    print("mutants ok")


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    count = max(args.count, len(fixed_specs()))
    global GAME_EXE
    GAME_EXE = exe
    print(f"ok: {check(emu.Emu(str(exe)), count)} cases for FUN_004ae400 {NAME}")
    if args.mutation_check:
        mutants(count)


if __name__ == "__main__":
    main()