# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004aedd0 (client_monster_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python client_monster_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004aedd0

FUN_004aedd0 (`0x4aedd0..0x4af1a1`) is the client's monster unit init: a unit in ECX
and a MonStats class index in EDX, a plain `RET`. XrefsTo on 0x4aedd0 returns two
unconditional calls and nothing else (measured 2026-12-14): FUN_004d89b0, the
client's own monster build, and FUN_004aff60, the client's monster unit command.

What the function does, read from its disassembly on 2026-12-14:

- The class indexes the MonStats table (`[0x744304] + 0xa78`, rows of 0x1a8, count
  at +0xa80). A negative class, one at or past the count, a null row, a row whose
  MonStats2 index at +0x18 is negative or past the MonStats2 count (`+0xa90`, rows
  of 0x134, count `+0xa98`) or a null MonStats2 row each end the call at once.
- The unit is torn down first: gfx_record_free (0x46ec10), FUN_00466cb0, inv_free
  on the unit's +0x60 with +0x60 cleared, unit_free_lightmap (0x464930) and
  skill_list_swap_light(unit, 0), whose old pointer goes out through 0x4743d0. The
  swap stores the 0 it is handed into +0x14, so the type-1 clear of a skill list's
  +0x2c that follows reads that 0 back and cannot run.
- The class lands in the unit's +0x4, the unit's +0x6c is cleared, and a unit with
  no monster data at +0x2c ends the call there.
- The rest fills the unit: an assert carrying the MonStats word at +0x32 shifted
  left by 8 (line 0x2b8), FUN_00649ff0, a gfx allocation through 0x63abd0 when the
  MonStats flag byte at +0xd matches 0x6ce26c, FUN_00626d40, the three fixed stats
  0x44 / 0x43 / 0x45 at 100, then the six resistance stats 0x24 / 0x25 / 0x27 /
  0x29 / 0x2b / 0x2d from the MonStats words at +0x144 with the difficulty FUN_0044dcd0
  answers picking the column (six bytes between stats, two bytes per difficulty),
  stats 7 and 6 at 0x8000, FUN_00624690, seed_rand_below over the unit's own seed at
  +0x20 with the bound at +0x48 into +0x44, the flag bits the MonStats2 row's +0x4
  and +0x5 bytes set against 0x6ce274 / 0x6ce280 / 0x6ce26c, the monstats row
  setter, the client event hook with the class, two further unit calls, a new path
  record at +0xa8 and the row's eight skills (+0x170 words, +0x198 level bytes) at
  line 0x2ea.
- A MonStats flag byte at +0xd clear against 0x6ce268 steps the unit's seed once
  more and hands the masked low word to FUN_006488a0, then the gfx record is built
  (0x4dc510) and the unit's mode value (the MonStats byte at +0x4d plus 2, or 2 when
  it sits at 8 or above; the class map 0x9c / 0xd3 / 0xf2 / 0xf3 / 0x14d / 0x20f and
  the difficulty can replace it) goes to unit_gfx_set_34 and unit_gfx_set_38.

The oracle hooks the 26 callees, seeds the two tables behind 0x744304 and the four
flag bytes, and compares the ordered log of the callees with their arguments plus the
whole unit block and the skill-list block afterwards. `--mutation-check` plants
defects in the model and requires each to be caught.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

import unicorn.x86_const as U

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4AEDD0

TABLE_PTR = 0x744304         # the client's data-table pointer
OFF_ROWS = 0xA78             # MonStats rows
OFF_ROW_COUNT = 0xA80
OFF_ROW2 = 0xA90             # MonStats2 rows
OFF_ROW2_COUNT = 0xA98
FLAG_A = 0x6CE268            # the seed step and the gfx gate
FLAG_B = 0x6CE26C            # the gfx allocation and the flag bit 4
FLAG_C = 0x6CE274            # the flag bit 2
FLAG_D = 0x6CE280            # the flag bit 0x20
FILE_WORD = 0x6DA5C8         # the ".\UNIT\Monster.cpp" string the asserts push
ROW_SIZE = 0x1A8
ROW2_SIZE = 0x134
ROW2_INDEX = 0x18            # the MonStats2 row a MonStats row names
ROW_FLAGS = 0x0D
ROW_MODE = 0x4D
ROW_SHIFT = 0x32
ROW_RESIST = 0x144
RESIST_STRIDE = 6
DIFF_STRIDE = 2
ROW_SKILLS = 0x170
ROW_LEVELS = 0x198
ROW2_FLAG_LOW = 0x04
UNIT_SIZE = 0x200
UNIT_TYPE = 0x00
UNIT_LEVEL = 0x04
UNIT_LIST = 0x14
UNIT_DATA = 0x2C
UNIT_SEED = 0x20
UNIT_BOUND = 0x48
UNIT_AI = 0x44
UNIT_GFX = 0x60
UNIT_INTERACT = 0x6C
UNIT_PATH = 0xA8
UNIT_FLAGS = 0xC4
UNIT_FLAGS2 = 0xC8
LIST_SIZE = 0x40
LIST_CLEAR = 0x2C
SKILLS = 8
RESIST_STATS = (0x24, 0x25, 0x27, 0x29, 0x2B, 0x2D)
FIXED_STATS = ((0x44, 100), (0x43, 100), (0x45, 100))
LOW_LEVELS = (0x9C, 0xD3)
MID_LEVELS = (0xF2, 0xF3)
HIGH_LEVEL = 0x14D
AI_LEVEL = 0x20F
ROW_ROWS = 0x220             # the MonStats rows one case can name
ROW2_ROWS = 24
MULT = 0x6AC690C5
M32 = 0xFFFF_FFFF
KEEP64 = 0xFFFF_FFFF_FFFF_FFFF
SEED_MASK = 0xFF_FFFF_FFFF3F
CALL_LIMIT = 4_000_000
MUTANT_CASES = 400


def s8(value):
    """The signed reading of a byte."""
    return value - 0x100 if value & 0x80 else value


def s16(value):
    """The signed reading of a 16-bit word."""
    value &= 0xFFFF
    return value - 0x1_0000 if value & 0x8000 else value


def s32(value):
    """The signed reading of a 32-bit word."""
    value &= M32
    return value - 0x1_0000_0000 if value & 0x8000_0000 else value


def u32(value):
    """The 32-bit word a register or a memory slot holds."""
    return value & M32


class CaseFailure(Exception):
    """One case disagrees with the model."""


class Model:
    """The function as a model: the callee log and the two blocks it leaves behind."""

    def __init__(self, cfg, claim=None):
        self.cfg = cfg
        self.claim = claim
        self.log = []
        self.difficulty_used = 0
        self.unit = bytearray(cfg["unit_image"])
        self.list = bytearray(cfg["list_image"])
        self.low, self.high = cfg["seed"]

    def get(self, offset):
        return struct.unpack_from("<I", self.unit, offset)[0]

    def put(self, offset, value):
        struct.pack_into("<I", self.unit, offset, u32(value))

    def word(self, offset):
        return s16(struct.unpack_from("<H", self.cfg["row"], offset)[0])

    def raw_word(self, offset):
        return struct.unpack_from("<H", self.cfg["row"], offset)[0]

    def byte(self, base, offset):
        return self.cfg[base][offset]

    def draw(self):
        """One step of the unit's seed LCG; the new low word."""
        new = (self.low * MULT + self.high) & KEEP64
        self.low = new & M32
        self.high = (new >> 32) & M32
        return self.low

    def rand_below(self, raw):
        """seed_rand_below's shape: 0 for n <= 0, a mask on a power of two."""
        count = s32(raw)
        if count <= 0:
            return 0
        count &= M32
        if count & (count - 1) == 0:
            return self.draw() & (count - 1)
        return self.draw() % count

    def difficulty(self):
        answers = self.cfg["difficulty"]
        value = answers[min(self.difficulty_used, len(answers) - 1)]
        self.difficulty_used += 1
        self.log.append(("difficulty",))
        return value

    def clamp(self, value):
        return 2 if value >= 8 else value

    def mode_block(self):
        """The difficulty driven mode value the class map jumps into."""
        value = self.difficulty()
        if value == 0:
            return 2
        if value == 1:
            return 3
        if value == 2:
            return 4
        return None

    def run(self):
        cfg = self.cfg
        claim = self.claim

        kind = cfg["type"]
        klass = cfg["class"]
        if s32(klass) < 0:
            return
        if s32(klass) >= s32(cfg["row_count"]):
            return
        index_offset = ROW2_INDEX + 4 if claim == "row2_index_off" else ROW2_INDEX
        pick = self.word(index_offset)
        if claim == "row2_index_masked":
            pick &= 0xFF
        if pick < 0:
            return
        if pick >= s32(cfg["row2_count"]):
            return

        self.log.append(("gfx_free", cfg["unit"]))
        self.log.append(("cleared", cfg["unit"], 0))
        self.log.append(("inv_free", self.get(UNIT_GFX)))
        if claim != "inventory_kept":
            self.put(UNIT_GFX, 0)
        self.log.append(("lightmap", cfg["unit"]))
        old_list = self.get(UNIT_LIST)
        light = 0
        if claim != "swap_store_dropped":
            self.put(UNIT_LIST, light)
        self.log.append(("skill_light", cfg["unit"], light))
        if old_list != 0:
            self.log.append(("swap_free", old_list))
        if kind == 1 and self.get(UNIT_LIST) != 0:
            listing = struct.unpack_from("<I", self.list, LIST_CLEAR)[0]
            if listing != 0:
                self.log.append(("log", 0x66, 0, FILE_WORD))
                struct.pack_into("<I", self.list, LIST_CLEAR, 0)

        if claim != "interact_clear_dropped":
            self.put(UNIT_INTERACT, 0)
        self.put(UNIT_LEVEL, klass)
        data = self.get(UNIT_DATA)
        if data == 0 and claim != "data_null_kept":
            return

        shift = self.word(ROW_SHIFT)
        shift = shift & 0xFFFF if claim == "shift_dropped" else u32((shift & 0xFFFF) << 8)
        self.log.append(("assert", data, shift, FILE_WORD, 0x2B8))
        self.log.append(("flagged", cfg["unit"], 0))

        if (self.byte("row", ROW_FLAGS) & self.byte("flag_b", 0)) != 0 and self.get(UNIT_GFX) == 0:
            if claim != "gfx_alloc_skipped":
                self.put(UNIT_GFX, cfg["gfx"])
                self.log.append(("gfx_alloc", 0, cfg["unit"]))

        self.log.append(("clear_all", cfg["unit"], 0, 0, 0))
        for stat, value in FIXED_STATS:
            self.log.append(("stat", cfg["unit"], stat, value, 0))

        column = self.difficulty() * (1 if claim == "resist_column_dropped" else DIFF_STRIDE)
        for index, stat in enumerate(RESIST_STATS):
            if claim == "resist_ids_swapped":
                stat = RESIST_STATS[(index + 1) % len(RESIST_STATS)]
            offset = ROW_RESIST + index * RESIST_STRIDE
            if claim == "resist_offset_off":
                offset += 2
            self.log.append(("stat", cfg["unit"], stat, u32(self.word(offset + column)), 0))
        self.log.append(("stat", cfg["unit"], 7, 0x8000, 0))
        self.log.append(("stat", cfg["unit"], 6, 0x8000, 0))
        self.log.append(("set_mode", cfg["unit"], 1))

        bound = self.get(UNIT_BOUND + 4) if claim == "rand_bound_off" else self.get(UNIT_BOUND)
        self.log.append(("rand", cfg["unit"] + UNIT_SEED, bound))
        self.put(UNIT_AI, self.rand_below(bound))
        self.put(UNIT_SEED, self.low)
        self.put(UNIT_SEED + 4, self.high)

        flags = self.get(UNIT_FLAGS)
        low = ROW2_FLAG_LOW + 1 if claim == "row2_flag_off" else ROW2_FLAG_LOW
        if claim != "flag_bit_two_dropped":
            take = (self.byte("row2", low) & self.byte("flag_c", 0)) != 0
            if claim == "flag_bit_two_inverted":
                take = not take
            flags = (flags | 2) if take else (flags & ~2)
        second = self.get(UNIT_FLAGS2)
        if claim != "flag_bit_32_kept":
            second &= ~0x40000
        self.put(UNIT_FLAGS2, second)

        if (self.byte("row2", low + 1) & self.byte("flag_d", 0)) == 0:
            flags |= 0x20
        else:
            flags &= ~0x20
        flags |= 0 if claim == "flag_bit_8_dropped" else 8
        take = (self.byte("row2", low + 1) & self.byte("flag_b", 0)) != 0
        if claim == "flag_bit_four_inverted":
            take = not take
        flags = (flags | 4) if take else (flags & ~4)
        self.put(UNIT_FLAGS, flags)

        self.log.append(("monstats_row", cfg["unit"], 0))
        self.log.append(("event_hook", cfg["unit"], klass))
        self.log.append(("post_a210", cfg["unit"]))
        self.log.append(("post_a020", cfg["unit"]))
        self.log.append(("path_new", 0))
        if claim != "path_store_dropped":
            self.put(UNIT_PATH, cfg["path"])

        limit = SKILLS - 1 if claim == "skill_count_short" else SKILLS
        for index in range(limit):
            skill = self.word(ROW_SKILLS + index * 2)
            if claim == "skill_negative_kept":
                skill = u32(skill)
            elif skill < 0:
                continue
            offset = ROW_LEVELS + 2 if claim == "skill_level_off" else ROW_LEVELS + index
            self.log.append(("skill", cfg["unit"], u32(skill), u32(s8(self.byte("row", offset))),
                             0, FILE_WORD, 0x2EA))

        if (self.byte("row", ROW_FLAGS) & self.byte("flag_a", 0)) == 0:
            if claim == "seed_step_dropped":
                self.log.append(("gfx_mask", data, self.get(UNIT_SEED)))
            else:
                self.draw()
                self.put(UNIT_SEED, self.low)
                self.put(UNIT_SEED + 4, self.high)
                mask = 0xFFFF_FFBF if claim == "seed_mask_wrong" else SEED_MASK
                self.log.append(("gfx_mask", data, self.low & mask))

        self.log.append(("gfx_record", cfg["unit"]))

        raw = self.byte("row", ROW_MODE)
        threshold = s8(raw) if claim == "mode_compare_signed" else raw
        mode_value = 2 if threshold >= 8 else raw + 2

        level = s32(self.get(UNIT_LEVEL))
        if level < 0 or level >= s32(cfg["row_count"]):
            level = -1
        low_levels = (0x9D, 0xD3) if claim == "mode_level_map_wrong" else LOW_LEVELS
        if level in low_levels or level in MID_LEVELS:
            picked = self.mode_block()
            if picked is not None:
                mode_value = picked
            if claim != "mode_clamp_dropped":
                mode_value = self.clamp(mode_value)
        elif level == HIGH_LEVEL:
            mode_value = 5
        else:
            if level == AI_LEVEL:
                self.log.append(("ai_set", cfg["unit"], 0xE3, 5, 0, 0, 0, 0, 0))
            if claim != "mode_clamp_dropped":
                mode_value = self.clamp(mode_value)

        if claim != "tail_order_swapped":
            self.log.append(("gfx_set_34", cfg["unit"], mode_value))
            self.log.append(("gfx_set_38", cfg["unit"], mode_value))
        else:
            self.log.append(("gfx_set_38", cfg["unit"], mode_value))
            self.log.append(("gfx_set_34", cfg["unit"], mode_value))


class Rig:
    """One emulator per case; the 26 callees record what reached them."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.cfg = None
        self.difficulty_used = 0
        self.rows = self.machine.alloc(ROW_ROWS * ROW_SIZE)
        self.row2s = self.machine.alloc(ROW2_ROWS * ROW2_SIZE)
        self.tables = self.machine.alloc(0x1000)
        self.machine.w32(TABLE_PTR, self.tables)
        self.machine.w32(self.tables + OFF_ROWS, self.rows)
        self.machine.w32(self.tables + OFF_ROW2, self.row2s)
        hooks = (
            (0x46EC10, self.on_gfx_free, 0),
            (0x466CB0, self.on_cleared, 0),
            (0x63AC40, self.on_inv_free, 1),
            (0x464930, self.on_lightmap, 0),
            (0x643A00, self.on_skill_light, 2),
            (0x4743D0, self.on_swap_free, 0),
            (0x40B3C0, self.on_log, 2),
            (0x648690, self.on_assert, 4),
            (0x649FF0, self.on_flagged, 2),
            (0x63ABD0, self.on_gfx_alloc, 2),
            (0x626D40, self.on_clear_all, 4),
            (0x627260, self.on_stat, 4),
            (0x44DCD0, self.on_difficulty, 0),
            (0x624690, self.on_set_mode, 2),
            (0x45C3E0, self.on_rand, 0),
            (0x4AE0A0, self.on_monstats_row, 0),
            (0x4AE4F0, self.on_event_hook, 0),
            (0x4AE210, self.on_post_a210, 0),
            (0x4AD020, self.on_post_a020, 0),
            (0x6438B0, self.on_path_new, 1),
            (0x647280, self.on_skill, 6),
            (0x6488A0, self.on_gfx_mask, 2),
            (0x4DC510, self.on_gfx_record, 0),
            (0x470390, self.on_ai_set, 6),
            (0x463E20, self.on_gfx_set_34, 0),
            (0x463E80, self.on_gfx_set_38, 0),
        )
        for address, handler, stack in hooks:
            self.machine.hook(address, handler, stack)

    def reg(self, name):
        return self.machine.mu.reg_read(getattr(U, "UC_X86_REG_" + name)) & M32

    def on_gfx_free(self, machine):
        self.log.append(("gfx_free", self.reg("ECX")))
        return 0

    def on_cleared(self, machine):
        self.log.append(("cleared", self.reg("ECX"), self.reg("EDX")))
        return 0

    def on_inv_free(self, machine):
        self.log.append(("inv_free", machine.arg(0)))
        return 0

    def on_lightmap(self, machine):
        self.log.append(("lightmap", self.reg("ECX")))
        return 0

    def on_skill_light(self, machine):
        unit = machine.arg(0)
        light = machine.arg(1)
        old = machine.r32(unit + UNIT_LIST)
        machine.w32(unit + UNIT_LIST, light)
        self.log.append(("skill_light", unit, light))
        return old

    def on_swap_free(self, machine):
        self.log.append(("swap_free", self.reg("ECX")))
        return 0

    def on_log(self, machine):
        self.log.append(("log", machine.arg(0), machine.arg(1), self.reg("EDX")))
        return 0

    def on_assert(self, machine):
        self.log.append(("assert", machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3)))
        return 0

    def on_flagged(self, machine):
        self.log.append(("flagged", machine.arg(0), machine.arg(1)))
        return 0

    def on_gfx_alloc(self, machine):
        self.log.append(("gfx_alloc", machine.arg(0), machine.arg(1)))
        return self.cfg["gfx"]

    def on_clear_all(self, machine):
        self.log.append(("clear_all", machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3)))
        return 0

    def on_stat(self, machine):
        self.log.append(("stat", machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3)))
        return 0

    def on_difficulty(self, machine):
        answers = self.cfg["difficulty"]
        value = answers[min(self.difficulty_used, len(answers) - 1)]
        self.difficulty_used += 1
        self.log.append(("difficulty",))
        return value

    def on_set_mode(self, machine):
        self.log.append(("set_mode", machine.arg(0), machine.arg(1)))
        return 0

    def on_rand(self, machine):
        block = self.reg("ECX")
        bound = self.reg("EDX")
        low = machine.r32(block)
        high = machine.r32(block + 4)
        new = (low * MULT + high) & KEEP64
        machine.w32(block, new & M32)
        machine.w32(block + 4, (new >> 32) & M32)
        count = s32(bound)
        if count <= 0:
            answer = 0
        elif (count & M32) & ((count & M32) - 1) == 0:
            answer = (new & M32) & ((count & M32) - 1)
        else:
            answer = (new & M32) % (count & M32)
        self.log.append(("rand", block, bound))
        return answer

    def on_monstats_row(self, machine):
        self.log.append(("monstats_row", self.reg("ECX"), self.reg("EDX")))
        return 0

    def on_event_hook(self, machine):
        self.log.append(("event_hook", self.reg("ECX"), self.reg("EAX")))
        return 0

    def on_post_a210(self, machine):
        self.log.append(("post_a210", self.reg("ECX")))
        return 0

    def on_post_a020(self, machine):
        self.log.append(("post_a020", self.reg("ECX")))
        return 0

    def on_path_new(self, machine):
        self.log.append(("path_new", machine.arg(0)))
        return self.cfg["path"]

    def on_skill(self, machine):
        self.log.append(("skill", machine.arg(0), machine.arg(1), machine.arg(2),
                         machine.arg(3), machine.arg(4), machine.arg(5)))
        return 0

    def on_gfx_mask(self, machine):
        self.log.append(("gfx_mask", machine.arg(0), machine.arg(1)))
        return 0

    def on_gfx_record(self, machine):
        self.log.append(("gfx_record", self.reg("ECX")))
        return 0

    def on_ai_set(self, machine):
        self.log.append(("ai_set", self.reg("ECX"), self.reg("EDX"),
                         *(machine.arg(index) for index in range(6))))
        return 0

    def on_gfx_set_34(self, machine):
        self.log.append(("gfx_set_34", self.reg("ECX"), self.reg("EDX")))
        return 0

    def on_gfx_set_38(self, machine):
        self.log.append(("gfx_set_38", self.reg("ECX"), self.reg("EDX")))
        return 0


CLAIMS = (
    "row2_index_off",
    "row2_index_masked",
    "row2_flag_off",
    "inventory_kept",
    "swap_store_dropped",
    "interact_clear_dropped",
    "data_null_kept",
    "shift_dropped",
    "gfx_alloc_skipped",
    "resist_offset_off",
    "resist_ids_swapped",
    "resist_column_dropped",
    "rand_bound_off",
    "flag_bit_two_dropped",
    "flag_bit_two_inverted",
    "flag_bit_32_kept",
    "flag_bit_four_inverted",
    "flag_bit_8_dropped",
    "skill_count_short",
    "skill_level_off",
    "skill_negative_kept",
    "seed_step_dropped",
    "seed_mask_wrong",
    "mode_compare_signed",
    "mode_level_map_wrong",
    "mode_clamp_dropped",
    "path_store_dropped",
    "tail_order_swapped",
)


def make_case(rig, rng):
    """One case's inputs: the tables, the flag bytes, the unit and the answers."""
    machine = rig.machine
    cfg = {}
    cfg["class"] = rng.choice((-1, -8, 0, 1, 2, 3, 7, 8, 46, 0x9C, 0xD3, 0xF2, 0xF3,
                               0x14D, 0x20F, rng.randrange(-4, 12), rng.randrange(0, 0x220)))
    if cfg["class"] >= 0:
        cfg["row_count"] = cfg["class"] + rng.choice((1, 1, 2, 40))
        if rng.random() < 0.15:
            cfg["row_count"] = cfg["class"]
    else:
        cfg["row_count"] = rng.choice((0, 1, 8, M32 - 1))
    cfg["row2_count"] = rng.choice((0, 1, 3, 16, ROW2_ROWS))

    address = rig.rows + max(cfg["class"], 0) * ROW_SIZE
    row = bytearray(rng.getrandbits(8) for _ in range(ROW_SIZE))
    struct.pack_into("<h", row, ROW2_INDEX, rng.choice((-1, -2, 0, 1, 2, 3, 15, 16, 24, 600,
                                                        rng.randrange(-3, 30))))
    struct.pack_into("<B", row, ROW_FLAGS, rng.getrandbits(8))
    struct.pack_into("<B", row, ROW_MODE, rng.choice((0, 1, 5, 6, 7, 8, 9, 200, 250, rng.getrandbits(8))))
    struct.pack_into("<H", row, ROW_SHIFT, rng.choice((0, 1, 0x80, 0xFF, rng.getrandbits(16))))
    for index in range(SKILLS):
        struct.pack_into("<h", row, ROW_SKILLS + index * 2,
                         rng.choice((-1, 0, 1, 46, 244, rng.randrange(-2, 600))))
        row[ROW_LEVELS + index] = rng.getrandbits(8)
    machine.mu.mem_write(address, bytes(row))
    cfg["row"] = row

    pick = max(struct.unpack_from("<h", row, ROW2_INDEX)[0], 0) % ROW2_ROWS
    row2 = bytearray(rng.getrandbits(8) for _ in range(ROW2_SIZE))
    machine.mu.mem_write(rig.row2s + pick * ROW2_SIZE, bytes(row2))
    cfg["row2"] = row2

    machine.w32(rig.tables + OFF_ROW_COUNT, cfg["row_count"])
    machine.w32(rig.tables + OFF_ROW2_COUNT, cfg["row2_count"])
    for flag in (FLAG_A, FLAG_B, FLAG_C, FLAG_D):
        machine.mu.mem_write(flag, bytes((rng.getrandbits(8),)))
    cfg["flag_a"] = bytearray(machine.read(FLAG_A, 1))
    cfg["flag_b"] = bytearray(machine.read(FLAG_B, 1))
    cfg["flag_c"] = bytearray(machine.read(FLAG_C, 1))
    cfg["flag_d"] = bytearray(machine.read(FLAG_D, 1))

    cfg["unit"] = machine.alloc(UNIT_SIZE)
    cfg["list"] = machine.alloc(LIST_SIZE)
    image = bytearray(UNIT_SIZE)
    listing = bytearray(LIST_SIZE)
    image[UNIT_TYPE:UNIT_TYPE + 4] = struct.pack("<I", rng.choice((0, 1, 1, 2, 3)))
    image[UNIT_LIST:UNIT_LIST + 4] = struct.pack("<I", rng.choice((0, 0, cfg["list"])))
    seed = (rng.getrandbits(32), rng.getrandbits(32))
    image[UNIT_SEED:UNIT_SEED + 8] = struct.pack("<II", *seed)
    image[UNIT_BOUND:UNIT_BOUND + 4] = struct.pack("<I", rng.choice((0, 1, 2, 4, 8, 16, 100, rng.getrandbits(32))))
    image[UNIT_AI:UNIT_AI + 4] = struct.pack("<I", rng.getrandbits(32))
    image[UNIT_DATA:UNIT_DATA + 4] = struct.pack("<I", rng.choice((0, 0, machine.alloc(0x40), 0x1234_5678)))
    image[UNIT_GFX:UNIT_GFX + 4] = struct.pack("<I", rng.choice((0, 0, machine.alloc(0x20))))
    image[UNIT_FLAGS:UNIT_FLAGS + 8] = struct.pack("<II", rng.getrandbits(32), rng.getrandbits(32))
    listing[LIST_CLEAR:LIST_CLEAR + 4] = struct.pack("<I", rng.choice((0, 1, machine.alloc(8))))
    machine.mu.mem_write(cfg["unit"], bytes(image))
    machine.mu.mem_write(cfg["list"], bytes(listing))
    cfg["unit_image"] = bytes(image)
    cfg["list_image"] = bytes(listing)
    cfg["seed"] = seed
    cfg["type"] = struct.unpack_from("<I", image, UNIT_TYPE)[0]
    cfg["difficulty"] = [rng.randrange(4) for _ in range(rng.randrange(1, 4))]
    cfg["gfx"] = rng.choice((0, machine.alloc(0x20), 0x5A5A_0000))
    cfg["path"] = rng.choice((0, machine.alloc(0x10)))
    return cfg


def verify(rig, cfg, stack_top, claim=None):
    """One case: run the function, then compare the log and the two blocks."""
    want = Model(cfg, claim)
    want.run()
    rig.cfg = cfg
    rig.log = []
    rig.difficulty_used = 0
    machine = rig.machine
    machine.call(FUNC, ecx=cfg["unit"], edx=u32(cfg["class"]), limit=CALL_LIMIT)
    if machine.mu.reg_read(U.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return within the budget")
    if machine.mu.reg_read(U.UC_X86_REG_ESP) != stack_top:
        raise CaseFailure(f"ESP is {machine.mu.reg_read(U.UC_X86_REG_ESP):08x} (want {stack_top:08x})")
    if rig.log != want.log:
        index = next((k for k in range(max(len(rig.log), len(want.log)))
                      if rig.log[k:k + 1] != want.log[k:k + 1]), 0)
        raise CaseFailure(f"the callee log differs at entry {index}:\n"
                          f"  got  {rig.log[index] if index < len(rig.log) else 'nothing'}\n"
                          f"  want {want.log[index] if index < len(want.log) else 'nothing'}")
    for name, address, size in (("unit", cfg["unit"], UNIT_SIZE), ("list", cfg["list"], LIST_SIZE)):
        before = getattr(want, name)
        after = machine.read(address, size)
        if after != bytes(before):
            offset = next((k for k in range(size) if after[k] != before[k]), 0)
            raise CaseFailure(f"the {name} block differs at +{offset:#x}: "
                              f"got {after[offset]:02x} (want {before[offset]:02x})")
    return None


def sweep(rig, seed, count, claim=None):
    stack_top = emu.STACK + emu.STACK_SIZE - 0x1000
    for number in range(count):
        cfg = make_case(rig, random.Random(seed + number))
        try:
            verify(rig, cfg, stack_top, claim)
        except CaseFailure as error:
            return f"case {number} (seed {seed + number}): {error}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--count", type=int, default=64)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = sweep(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases of the client monster init FUN_{FUNC:08x}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = sweep(rig, args.seed + 9000, MUTANT_CASES, claim)
            if not caught:
                raise SystemExit(f"mutant FUN_{FUNC:08x}.{claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()
