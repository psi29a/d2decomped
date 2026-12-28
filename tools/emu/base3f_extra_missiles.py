# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x5a6b70 extra missiles of game.exe 1.14d, against a model transcribed
from its disassembly.

Run: cd tools/emu && .venv/bin/python base3f_extra_missiles.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005a6b70

`FUN_005a6b70` (0x5a6b70..0x5a6d4c) takes three stack words and returns with `RET 0xc`:
the first is a game struct, the second a unit and the third a missile id.

    005a6b77  MOV ESI,[EBP + 0xc]         ; the unit; a null one leaves at once
    005a6b82  CMP dword ptr [ESI],1       ; a monster, or nothing happens
    005a6b8d  MOV ECX,[ESI + 4]           ; its class id, bounded by [[0x744304]+0xa80]
    005a6ba8  IMUL EAX,EAX,0x1a8
    005a6bae  ADD EAX,[ECX + 0xa78]       ; the class record; a zero sum keeps the class id
    005a6bb6  MOVSX ECX,word ptr [EAX + 2]   ; its base id, which must be under the count ...
    005a6bce  CMP ECX,0x3f                ; ... and equal 63, or nothing happens
    005a6bdc  MOV EDI,[ESI + 0x2c]        ; the unit's path, kept at [EBP - 8]
    005a6be4  CALL 0x00553540             ; FUN_00553540(game, unit), the cast at, kept at [EBP-0x14]
    005a6bf3  CALL 0x00648a00             ; with no cast at: the words at path +0x10 and +0x12 ...
    005a6bfc  CALL 0x00648a10             ; ... zero extended into [EBP-0x10] and [EBP-0xc]
    005a6c05  CMP dword ptr [EBX],2       ; with one: types 2, 4 and 5 read their path's dwords
    005a6c0f  CMP EAX,5                   ; ... +0xc and +0x10 with no null check, the other types
    005a6c1c  CALL 0x006488c0             ; ... take path_get_x / path_get_y, or 0 with no path
    005a6c6b  CALL 0x00648b90             ; FUN_00648b90(path, 0) before anything else, EDI = 5
    005a6c73  CALL 0x00650e30             ; the block at [EBP - 0x1c]: word 0 = 1, word 1 = 0x29a
    005a6c80  CALL 0x00650e40             ; then word 0 = 0x53454953 over it, word 1 = 0x29a again
    005a6c8d  MOV dword ptr [EBP - 0x18], ECX   ; and word 1 comes from the unit's own +0xc
    005a6cb7  MOVSX ESI,word ptr [EAX + ECX*2 + 0x62]   ; aip3 of the class record, by difficulty
    005a6cc4 -> loop while that count is above 0
    005a6ccc  MUL EDX (0x6ac690c5)        ; the two block words are folded twice an iteration
    005a6cd7  TEST al,1 ...               ; ... an odd low word negates [EBP-4] ...
    005a6cf0  TEST al,1 ...               ; ... and the next one EDI, which hold the two offsets
    005a6d10  CALL 0x00648ad0             ; FUN_00648ad0(path, x offset + base x, y offset + base y)
    005a6d2d  CALL 0x0056ecb0             ; then one missile: ECX the game, EDX the id, the unit first
    005a6d41  CALL 0x00648b90             ; last, FUN_00648b90(path, the cast at)

So a monster of base id 63 fires `aip3` of its class record (the signed word at
record `+0x62`, indexed by the difficulty byte at game `+0x6d`) around the place it
aims at: each one moves a point of the path to that place plus an offset that starts
at 5 and only ever changes sign, then asks `FUN_0056ecb0` for one missile. Which of
the four combinations of signs each one takes comes from the parity of two folds over
the block that `FUN_00650e30` and `FUN_00650e40` write and that the unit's `+0xc`
seeds, so it depends on nothing but that seed and the count. The unit's own path words
stand in for the aimed place when there is no cast at, `FUN_00648b90` runs once before
the loop with 0 and once after it with the cast at, and no record word is written here.

Names from names.tsv and the research notes: `FUN_00553540` answers a unit's cast at
(skills.md "The skill target point"), `FUN_00648ad0` stamps a path's target words
(`unit_path_coords_apply`, collision.md), `FUN_00648b90` is `unit_set_target`'s helper
(names.tsv 00620d30), `FUN_006488c0` / `0x648900` are `path_get_x` / `path_get_y` and
`FUN_0056ecb0` builds one missile (`srvdo_quick_strike`). stubs.md attributes this
function to the quill rats' extra spikes with an empty `aip3`; no game data is on this
machine, so that attribution stays a lead. The oracle maps page 0 so the reads through
a null pointer (the tile pair, and a null unit) answer planted words.

## The oracle

The cast-at lookup, the path stamp, the target helper and the missile builder are hooked
with their own stack word counts; `path_get_x` / `_y`, `FUN_00648a00` / `0x648a10`,
`FUN_00650e30` and `FUN_00650e40` run as game.exe wrote them, on paths the oracle lays
out. The class table holder `0x744304` points at a block the oracle lays out, so the base
id and the `aip` words are known, and the game's difficulty byte is planted per case. The
observables are the ordered calls with their arguments, the eight stack words of each
missile request and the two block words the run leaves in its frame. `--mutation-check`
plants one defect at a time in the model and requires each of them to be caught. Checks
game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX)

import emu

FUNC = 0x5A6B70
NAME = "monster_step_spot"
STOCK = bytes.fromhex("558BEC83EC1C56")     # push ebp; mov ebp,esp; sub esp,0x1c; push esi
TARGET_OF = 0x553540                                   # (game, unit) -> the cast at, ret 8
POINT_MOVE = 0x648AD0                                  # (path, x, y), ret 0xc
PATH_TARGET = 0x648B90                                 # (path, target or 0), ret 8
MISSILE = 0x56ECB0                                     # ECX the game, EDX the id, ret 0x20
TABLE_HOLDER = 0x744304                                # the class table holder
TABLE_BASE = 0xA78                                     # the record array
TABLE_COUNT = 0xA80                                    # the record count
CLASS_RECORD = 0x1A8                                   # one class record
CLASS_COUNT = 0x40                                     # this oracle's layout, under every id it gates on
RECORD_SLOTS = 0x200                                   # how much room that array gets
UNIT_TYPE = 0x0                                        # a monster is type 1
UNIT_CLASS = 0x4                                       # its class id
UNIT_BLOCK_SEED = 0xC                                  # the word the block's second half takes
UNIT_PATH = 0x2C                                       # its path struct
PATH_SUBTILE_X = 0x2                                   # what path_get_x reads ...
PATH_SUBTILE_Y = 0x6                                   # ... and what path_get_y reads
PATH_TARGET_X = 0x10                                   # the words FUN_00648a00 / _b90 write ...
PATH_TARGET_Y = 0x12                                   # ... and read, zero extended
ENEMY_TILE_X = 0xC                                     # the dwords types 2, 4 and 5 read ...
ENEMY_TILE_Y = 0x10                                    # ... with no null check
ENEMY_ALT_X = 0x8                                      # two words either side of them, which another
ENEMY_ALT_Y = 0x14                                     # reading would take for the pair
AIP_THIRD = 0x62                                       # the count word of the record, aip3
AIP_FOURTH = 0x68                                      # the column after it
DIFFICULTIES = 3                                       # how many difficulties this oracle plants
DIFFICULTY_BYTE = 0x6D                                 # the game's difficulty byte
BASE_GATE = 0x3F                                       # base 63 alone goes on
PAGE_MONSTER_TYPE = 1                                  # page 0 stands in for a null unit ...
PAGE_UNIT_CLASS = 0x20                                 # ... and for a path read through a null pointer
PAGE_SUBTILE_X = 0xBEEF
PAGE_SUBTILE_Y = 0xCABB
PAGE_TILE_X = 0xD00D
PAGE_TILE_Y = 0xDEAD
BLOCK_FIRST_WORD = -0x1C                               # the block's two words in the frame
BLOCK_SECOND_WORD = -0x18
BLOCK_SEED_FIRST = 0x53454953                          # what FUN_00650e40 writes over the 1
BLOCK_INIT_SECOND = 0x29A                              # what both initialisers write at +4
FOLD_CONSTANT = 0x6AC690C5                             # what the block is multiplied by, twice an iteration
STEP_START = 5                                         # the two offsets start here and only change sign
MISSILE_ARG_COUNT = 8                                  # the stack words of FUN_0056ecb0's call, unit first
MISSILE_ARGS_TAIL = (0, 1, 0, 0, 0, 0, 0)              # ... past that one, which names the unit
CALL_LIMIT = 200000
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def _u32(value):
    return value & 0xFFFFFFFF


def _s16(value):
    value &= 0xFFFF
    return value - 0x10000 if value >= 0x8000 else value


class CaseFailure(Exception):
    """One case that does not match the model."""


class Rig:
    """One emulator for many runs; the helpers are the oracle's and the body
    runs as game.exe wrote it."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.frame = 0
        self.target = 0
        self.unit = machine.alloc(0x200)
        self.path = machine.alloc(0x40)
        self.enemy = machine.alloc(0x200)
        self.enemy_path = machine.alloc(0x80)
        self.game = machine.alloc(0x100)
        self.table = machine.alloc(0xA88 + CLASS_RECORD * RECORD_SLOTS)
        self.records = self.table + 0xA88
        # the first page, so a unit or a path read through zero answers planted words
        machine.mu.mem_map(0, 0x1000)
        head = bytes(machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise CaseFailure(f"FUN_{FUNC:08x} does not open with the {head.hex()} this oracle reads")
        machine.w32(UNIT_TYPE, PAGE_MONSTER_TYPE)
        machine.w32(UNIT_CLASS, PAGE_UNIT_CLASS)
        machine.w32(0 + PATH_SUBTILE_X, PAGE_SUBTILE_X)
        machine.w32(0 + PATH_SUBTILE_Y, PAGE_SUBTILE_Y)
        machine.w32(0 + ENEMY_TILE_X, PAGE_TILE_X)
        machine.w32(0 + ENEMY_TILE_Y, PAGE_TILE_Y)
        machine.w32(TABLE_HOLDER, self.table)
        machine.w32(self.table + TABLE_BASE, self.records)
        machine.w32(self.table + TABLE_COUNT, CLASS_COUNT)

    def install(self):
        machine = self.machine
        machine.hook(TARGET_OF, self.on_target_of, 2)
        machine.hook(POINT_MOVE, self.on_point_move, 3)
        machine.hook(PATH_TARGET, self.on_path_target, 2)
        machine.hook(MISSILE, self.on_missile, 8)

    # ---- the hooks ------------------------------------------------------
    def _frame(self, machine):
        frame = _u32(machine.mu.reg_read(UC_X86_REG_EBP))
        self.frame = frame or self.frame
        return self.frame

    def on_target_of(self, machine):
        self._frame(machine)
        self.events.append(("target_of", _u32(machine.arg(0)), _u32(machine.arg(1))))
        return self.target

    def on_point_move(self, machine):
        self._frame(machine)
        self.events.append(("point", _u32(machine.arg(0)), _u32(machine.arg(1)), _u32(machine.arg(2))))
        return 0

    def on_path_target(self, machine):
        self._frame(machine)
        self.events.append(("path_target", _u32(machine.arg(0)), _u32(machine.arg(1))))
        return 0

    def on_missile(self, machine):
        self._frame(machine)
        words = tuple(_u32(machine.arg(index)) for index in range(MISSILE_ARG_COUNT))
        self.events.append(("missile", _u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                            _u32(machine.mu.reg_read(UC_X86_REG_EDX)), words))
        return 0

    # ---- one case -------------------------------------------------------
    def plant(self, cfg):
        machine = self.machine
        for address in (self.unit, self.enemy, self.path, self.enemy_path, self.game):
            machine.mu.mem_write(address, b"\0" * 0x80)
        machine.w32(self.unit + UNIT_TYPE, _u32(cfg["type"]))
        machine.w32(self.unit + UNIT_CLASS, _u32(cfg["klass"]))
        machine.w32(self.unit + UNIT_BLOCK_SEED, _u32(cfg["block_seed"]))
        machine.w32(self.unit + UNIT_PATH, _u32(cfg["path"]))
        machine.mu.mem_write(self.path + PATH_TARGET_X, struct.pack("<HH", _u32(cfg["own_x"]) & 0xFFFF,
                                                                   _u32(cfg["own_y"]) & 0xFFFF))
        machine.mu.mem_write(self.enemy_path + PATH_SUBTILE_X, struct.pack("<I", _u32(cfg["enemy_x"])))
        machine.mu.mem_write(self.enemy_path + PATH_SUBTILE_Y, struct.pack("<I", _u32(cfg["enemy_y"])))
        machine.w32(self.enemy_path + ENEMY_TILE_X, _u32(cfg["enemy_tile_x"]))
        machine.w32(self.enemy_path + ENEMY_TILE_Y, _u32(cfg["enemy_tile_y"]))
        machine.w32(self.enemy_path + ENEMY_ALT_X, cfg["enemy_alt_x"])
        machine.w32(self.enemy_path + ENEMY_ALT_Y, cfg["enemy_alt_y"])
        machine.w32(self.enemy + UNIT_TYPE, _u32(cfg["enemy_type"]))
        machine.w32(self.enemy + UNIT_PATH, _u32(cfg["enemy_path"]))
        machine.mu.mem_write(self.game + DIFFICULTY_BYTE, bytes([_u32(cfg["difficulty"]) & 0xFF]))
        at = self.records + _u32(cfg["klass"]) * CLASS_RECORD
        machine.mu.mem_write(at, struct.pack("<h", cfg["base_id_alt"]))
        machine.mu.mem_write(at + 2, struct.pack("<h", cfg["base_id"]))
        for offset, column in ((0x5C, cfg["counts_second"]), (AIP_THIRD, cfg["counts"]),
                               (AIP_FOURTH, cfg["counts_fourth"])):
            machine.mu.mem_write(at + offset,
                                 struct.pack("<3h", *(column[index % len(column)] for index in range(DIFFICULTIES))))

    def run(self, cfg):
        """The events and the two block words the run leaves."""
        machine = self.machine
        self.events = []
        self.frame = 0
        self.target = _u32(cfg["target"])
        self.plant(cfg)
        machine.call(FUNC, _u32(cfg["game"]), _u32(cfg["unit"]), _u32(cfg["missile_id"]),
                     limit=CALL_LIMIT, require_return=True)
        if not self.frame:
            return {"events": tuple(self.events), "block": None}
        block = (machine.r32((self.frame + BLOCK_FIRST_WORD) & 0xFFFFFFFF),
                 machine.r32((self.frame + BLOCK_SECOND_WORD) & 0xFFFFFFFF))
        return {"events": tuple(self.events), "block": block}


def build(rig, seed, **overrides):
    """A case: the game's difficulty, the unit and its class record, the cast at."""
    rng = random.Random(seed)
    cfg = {"seed": seed}
    cfg.update(overrides)
    cfg.setdefault("game", rig.game)
    cfg.setdefault("unit", rig.unit)
    cfg.setdefault("missile_id", rng.randrange(0x100, 0x200))
    cfg.setdefault("type", rng.choice((1, 1, 0)))
    cfg.setdefault("klass", rng.choice((rng.randrange(CLASS_COUNT), PAGE_UNIT_CLASS, 0x300)))
    cfg.setdefault("base_id", rng.choice((BASE_GATE, BASE_GATE, 0x44, 0x2A)))
    cfg.setdefault("base_id_alt", rng.choice((BASE_GATE, 0x2A, 0x51)))
    cfg.setdefault("block_seed", rng.randrange(1 << 32))
    cfg.setdefault("path", rig.path)
    cfg.setdefault("target", rng.choice((rig.enemy, rig.enemy, 0)))
    cfg.setdefault("enemy_type", rng.choice((-1, 1, 2, 3, 4, 5, 6)))
    cfg.setdefault("enemy_path", rig.enemy_path)
    cfg.setdefault("own_x", rng.getrandbits(9))
    cfg.setdefault("own_y", rng.getrandbits(9))
    cfg.setdefault("enemy_x", rng.getrandbits(16))
    cfg.setdefault("enemy_y", rng.getrandbits(16))
    cfg.setdefault("enemy_tile_x", rng.getrandbits(17))
    cfg.setdefault("enemy_tile_y", rng.getrandbits(17))
    cfg.setdefault("enemy_alt_x", rng.getrandbits(16) ^ 0x4000)
    cfg.setdefault("enemy_alt_y", rng.getrandbits(16) ^ 0x8000)
    cfg.setdefault("difficulty", rng.randrange(DIFFICULTIES))
    small = (0, 1, 2, 3)
    cfg.setdefault("counts", tuple(rng.choice(small) for _ in range(DIFFICULTIES)))
    cfg.setdefault("counts_second", tuple(rng.choice((-2, -1, 1, 6)) for _ in range(DIFFICULTIES)))
    cfg.setdefault("counts_fourth", tuple(rng.choice((-3, 0, 5, 8)) for _ in range(DIFFICULTIES)))
    return cfg


def fold(word_first, word_second, claim=None):
    """The two block words through one iteration, with the two offsets' new parity.

    The code multiplies by `FOLD_CONSTANT` twice: the first product gains the other word
    and its carry, then an odd low word negates the x offset; the second product takes
    that carry and an odd low word negates the y one."""
    product = _u32(word_first) * FOLD_CONSTANT
    high_one, low_one = product >> 32, _u32(product)
    total = low_one + _u32(word_second)
    first = _u32(total)
    carried = (high_one + (1 if total > 0xFFFFFFFF else 0)) & 0xFFFFFFFF
    if claim == "first_fold_add_dropped":
        first = low_one
    flips_x = bool(first & 1) and claim != "first_parity_dropped"

    product = first * FOLD_CONSTANT
    high_two, low_two = product >> 32, _u32(product)
    total = low_two + carried
    second = _u32(total)
    flips_y = bool(second & 1) and claim != "second_parity_dropped"
    if claim == "fold_constant_wrong":
        return _u32(word_first + FOLD_CONSTANT), _u32(word_second + 1), flips_x, flips_y
    if claim == "parity_offsets_swapped":
        flips_x, flips_y = flips_y, flips_x
    if claim == "second_fold_add_dropped":
        second = low_two
    if claim == "offsets_shared":
        flips_y = False
    return second, (high_two + (1 if total > 0xFFFFFFFF else 0)) & 0xFFFFFFFF, flips_x, flips_y


def model(cfg, claim=None):
    """The events and the block words the run should leave."""
    game = _u32(cfg["game"])
    unit = _u32(cfg["unit"])
    path = _u32(cfg["path"])

    def empty():
        return {"events": (), "block": None}

    if unit == 0 and claim != "unit_null_test_dropped":
        return empty()
    # a read through a null unit or a null path answers the page this oracle plants
    type_word = cfg["type"] if unit else PAGE_MONSTER_TYPE
    klass = _u32(cfg["klass"]) if unit else PAGE_UNIT_CLASS
    if type_word != 1 and claim != "type_gate_dropped":
        return empty()
    base_id = cfg["base_id_alt"] if claim == "base_head_wrong" else cfg["base_id"]
    in_table = 0 <= klass < CLASS_COUNT or claim == "class_bound_dropped"
    gate = BASE_GATE + 1 if claim == "gate_value_wrong" else BASE_GATE
    if not in_table or _s16(base_id) != gate:
        return empty()

    events = []
    target = _u32(cfg["target"])
    if claim == "target_call_swapped":
        events.append(("target_of", unit, game))
    else:
        events.append(("target_of", game, unit))

    if target:
        enemy_type = cfg["enemy_type"]
        tile_read = enemy_type in (2, 4, 5) or claim == "coordinate_source_dropped"
        if tile_read:
            if not _u32(cfg["enemy_path"]):
                # the pair is read through the null path with no check, so page 0 answers it
                base_x, base_y = (0, 0) if claim == "tile_null_zeroes" else (PAGE_TILE_X, PAGE_TILE_Y)
            elif claim == "tile_offset_wrong":
                base_x, base_y = _u32(cfg["enemy_alt_x"]), _u32(cfg["enemy_alt_y"])
            else:
                base_x, base_y = _u32(cfg["enemy_tile_x"]), _u32(cfg["enemy_tile_y"])
        elif not _u32(cfg["enemy_path"]):
            base_x, base_y = PAGE_SUBTILE_X, PAGE_SUBTILE_Y
        else:
            base_x, base_y = _u32(cfg["enemy_x"]), _u32(cfg["enemy_y"])
    elif claim == "own_word_sign_extended":
        base_x, base_y = _s16(cfg["own_x"]) & 0xFFFFFFFF, _s16(cfg["own_y"]) & 0xFFFFFFFF
    elif claim == "own_coordinate_slots_swapped":
        base_x, base_y = cfg["own_y"] & 0xFFFF, cfg["own_x"] & 0xFFFF
    else:
        base_x, base_y = cfg["own_x"] & 0xFFFF, cfg["own_y"] & 0xFFFF

    if claim != "pre_clear_dropped":
        events.append(("path_target", path, 0))

    word_first, word_second = BLOCK_SEED_FIRST, _u32(cfg["block_seed"])
    if claim == "second_init_kept":
        word_first, word_second = 1, BLOCK_INIT_SECOND
    elif claim == "block_seed_first_wrong":
        word_first = BLOCK_SEED_FIRST - 1
    elif claim == "block_seed_from_another_word":
        word_second = _u32(cfg["block_seed"]) ^ 0x5A5A
    offset_x = STEP_START + (1 if claim == "step_start_wrong" else 0)
    offset_y = offset_x

    column = cfg["counts_fourth"] if claim == "count_column_wrong" else cfg["counts"]
    slot = _u32(cfg["difficulty"]) % len(column)
    count = _s16(column[slot])
    floor = -1 if claim == "loop_runs_one_more" else (1 if claim == "loop_stops_early" else 0)

    while count > floor:
        word_first, word_second, flips_x, flips_y = fold(word_first, word_second, claim)
        offset_x = -offset_x if flips_x else offset_x
        offset_y = -offset_y if flips_y else offset_y
        events.append(("point", path, _u32(base_x + offset_x), _u32(base_y + offset_y)))
        missile_id = unit if claim == "missile_id_from_the_unit" else _u32(cfg["missile_id"])
        first_word = game if claim == "missile_first_word_is_the_game" else unit
        events.append(("missile", game, missile_id, (first_word,) + MISSILE_ARGS_TAIL))
        count -= 1

    final = 0 if claim == "final_target_zeroed" else target
    if claim != "final_call_dropped":
        pair = (final, path) if claim == "final_call_swapped" else (path, final)
        events.append(("path_target", _u32(pair[0]), _u32(pair[1])))

    return {"events": tuple(events), "block": (word_first, word_second)}


NAMED_CASES = (
    ("a unit that is not a monster", dict(type=0, klass=0x20, base_id=BASE_GATE)),
    ("a null unit", dict(type=1, unit=0, klass=0x20, base_id=BASE_GATE, target=0)),
    ("another base id", dict(type=1, klass=0x20, base_id=0x44, base_id_alt=BASE_GATE,
                             difficulty=0, counts=(2, 2, 2))),
    ("a base id one past the gate", dict(type=1, klass=0x20, base_id=BASE_GATE + 1, base_id_alt=BASE_GATE,
                                         difficulty=1, counts=(1, 3, 1))),
    ("a class id past the table", dict(type=1, klass=CLASS_COUNT + 5, base_id=BASE_GATE, target=0,
                                       difficulty=2, counts=(1, 1, 2))),
    ("no cast at, two missiles from its own path",
     dict(type=1, klass=0x20, base_id=BASE_GATE, target=0, own_x=9, own_y=0xFFFE,
          difficulty=0, counts=(2, 2, 2))),
    ("a type 2 cast at with no path",
     dict(type=1, klass=0x20, base_id=BASE_GATE, enemy_type=2, enemy_path=0,
          difficulty=1, counts=(1, 2, 1))),
    ("a type 3 cast at reads its subtiles",
     dict(type=1, klass=0x20, base_id=BASE_GATE, enemy_type=3, enemy_x=30, enemy_y=40,
          difficulty=2, counts=(2, 2, 2))),
    ("the tile pair read one word low",
     dict(type=1, klass=0x20, base_id=BASE_GATE, enemy_type=4, difficulty=0, counts=(3, 3, 3))),
    ("a count of zero stops the loop",
     dict(type=1, klass=0x20, base_id=BASE_GATE, enemy_type=5, difficulty=1, block_seed=0x9E3779B9,
          counts=(4, 0, 4), counts_fourth=(6, 6, 6))),
    ("the count of another column",
     dict(type=1, klass=0x20, base_id=BASE_GATE, enemy_type=6, difficulty=2,
          counts=(1, 1, 1), counts_second=(4, 4, 4), counts_fourth=(5, 5, 5))),
    ("three missiles around a type 5 cast at",
     dict(type=1, klass=0x20, base_id=BASE_GATE, enemy_type=5, block_seed=0x1234_ABCD,
          difficulty=0, counts=(3, 3, 3))),
    ("a count of minus one runs nothing",
     dict(type=1, klass=0x20, base_id=BASE_GATE, target=0, own_x=4, own_y=5,
          difficulty=1, counts=(-1, -1, -1))),
)


def _shown(value):
    """An address reads the same way on both sides of a comparison."""
    if isinstance(value, (list, tuple)):
        return tuple(_shown(item) for item in value)
    return f"{value:#x}" if isinstance(value, int) and value >= emu.HEAP else value


def _events(events):
    return tuple((tag,) + _shown(payload) for tag, *payload in events)


def verify(rig, cfg, claim=None):
    """One case against the model."""
    wanted = model(cfg, claim)
    got = rig.run(cfg)
    have, want = _events(got["events"]), _events(wanted["events"])
    if have != want:
        index = next((i for i, pair in enumerate(zip(have, want, strict=False)) if pair[0] != pair[1]),
                     min(len(have), len(want)))
        shown_have = f"{have[index]}" if index < len(have) else None
        shown_want = f"{want[index]}" if index < len(want) else None
        raise CaseFailure(f"event {index} is {shown_have}, want {shown_want}")
    if got["block"] != wanted["block"]:
        raise CaseFailure(f"the block words are {got['block'] and [hex(v) for v in got['block']]}, "
                          f"want {wanted['block'] and [hex(v) for v in wanted['block']]}")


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
        try:
            verify(rig, build(rig, args.seed + made, **overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("unit_null_test_dropped", "type_gate_dropped", "class_bound_dropped",
                  "base_head_wrong", "gate_value_wrong", "target_call_swapped",
                  "coordinate_source_dropped", "tile_null_zeroes", "tile_offset_wrong",
                  "own_word_sign_extended", "own_coordinate_slots_swapped",
                  "pre_clear_dropped", "second_init_kept", "block_seed_first_wrong",
                  "block_seed_from_another_word", "first_fold_add_dropped",
                  "second_fold_add_dropped", "fold_constant_wrong", "parity_offsets_swapped",
                  "first_parity_dropped", "second_parity_dropped", "offsets_shared",
                  "step_start_wrong", "count_column_wrong", "loop_stops_early", "loop_runs_one_more",
                  "final_target_zeroed", "final_call_dropped", "final_call_swapped",
                  "missile_first_word_is_the_game", "missile_id_from_the_unit")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(NAMED_CASES):
                try:
                    verify(rig, build(rig, args.seed + 900000 + index, **overrides), claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 80:
                try:
                    verify(rig, build(rig, args.seed + 9000 + probe), claim=claim)
                    caught = False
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