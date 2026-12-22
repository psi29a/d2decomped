# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004cea00 (quake_decal_scatter) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python quake_decal_scatter.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004cea00

`FUN_004cea00` (0x4cea00..0x4cecaf, 687 bytes) is the scatter behind quake
debris. `quake_decal_forward` (`FUN_004cecc0`, quake-decal-forward.md) forwards
its unit and missile into it with a Missiles.txt row id and a magnitude (6 from
the [0xc9, 0xe1) age range, 0x14 otherwise; XrefsTo on 2026-12-21 lists that one
caller). collision.md:2543 leaves its body untraced; this reads it.

    fastcall + two stack words, ret 0x8
    ECX           the unit (the owner)
    EDX           the missile the scatter runs for
    [ebp+0x8]     row     a Missiles.txt row id
    [ebp+0xc]     mag     the magnitude; collision.md's 6 / 0x14

    if s32(row) < 0: return
    table = [0x744304]; count = [table+0xb6c]; base = [table+0xb64]
    if row >= count or base + row*0x1a4 == 0: return
    record = base + row*0x1a4
    if unit_room(missile) == 0: return                       ; FUN_00620bb0, ret 4
    bound = sign16(word[record+0x1e])
    if s32(row) < bound:                                     ; the row advances at random
        n = bound - row + 1
        seed_rand_below(missile's own seed, n)               ; FUN_0045c3e0 runs for real
        row += answer; if s32(row) < 0 or row >= count: return
        record = base + row*0x1a4; if zero: return
    block (0x5c bytes, zeroed): [0] 1, [+4] the unit, [+0x10] the selected row
    index, [+0x2c]/[+0x30] the missile's skill and level through FUN_0064a280 /
    FUN_0064a210 (ret 4 each)
    m2 = mag*mag; up to four trials:
        two draws on the missile's own seed, each n = 2*mag+1 (an inlined
        seed_rand_below): signed n under 1 answers 0 with no step, else one
        step low*0x6ac690c5+high then lo&(n-1) when (2m)&(2m+1) is zero,
        else lo % n; jitter = answer - mag
        if jx*jx + jy*jy > m2: next trial                    ; unsigned compare
        x0, y0 read one field, the pointer at missile+0x2c: for types 2, 4 and 5
        a data block (+0xc / +0x10), otherwise a path through FUN_006488c0 /
        FUN_00648900 (a null pointer reads 0 on the path side)
        x = jx + x0, y = jy + y0
        unit_room(missile); then the cell at that point,
        FUN_00463740 — the pair shares one pushed word and the cell's ret 4
        pops it. A null cell is the next trial.
        unit_blocked_at(cell, x, y, 0, 1) (ret 0x14): nonzero is the next trial.
        block[+0x14]/[+0x18] = x/y; FUN_004cd540(block), ECX the block. A zero
        spawn answer is the next trial; otherwise FUN_004da000(spawn), then the
        position and velocity setters (FUN_004da1d0 / FUN_004da200) with
        record+0x58 and -record+0x5c — doubled when mag == 6 — and the function
        returns.

The rig keeps a Missiles.txt table block at 0x744304 with its row base and
count, a row array (each row's +0x1e word, +0x58 and +0x5c dwords), one unit
value and one missile block with a scripted seed, type and source pointer; the
zeroed blocks around the row array make out-of-range reads answer 0 as they do
in memory. The unit_room, the cell lookup, the two path getters, the two
skill/level getters, the blocked test, the spawn, motion_new and the two motion
setters are hooked; each records its arguments and answers a scripted sequence
that repeats its last word. The row-randomisation draw runs game.exe's own
`FUN_0045c3e0`; the four inlined trial draws run against the real memory seed,
so the seed's state after the run is compared too. The observables are the
recorded calls with their arguments, ESP and EIP. `--mutation-check` plants one
defect per run in the model; a mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x4CEA00
NAME = "quake_decal_scatter"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ROW_TABLE = 0x744304           # the Missiles.txt table block
ROW_BASE = 0xB64               # its row array pointer
ROW_COUNT = 0xB6C              # its row count
ROW_STRIDE = 0x1A4
FIELD_BOUND = 0x1E             # the row word that bounds the random advance
FIELD_SPEED = 0x58             # the chosen row's motion speed word
FIELD_VEL = 0x5C               # the chosen row's motion velocity word
UNIT_ROOM = 0x620BB0           # the room of a unit, ret 4
CELL_AT = 0x463740             # the cell at a point, ret 4 (its y is the shared stack word)
PATH_GET_X = 0x6488C0          # the path's x, ret 4
PATH_GET_Y = 0x648900          # the path's y, ret 4
BLOCKED_AT = 0x64D910          # unit_blocked_at(room, x, y, pattern, mask), ret 0x14
SKILL_GET = 0x64A280           # the missile's skill, ret 4
LEVEL_GET = 0x64A210           # the missile's level, ret 4
SPAWN = 0x4CD540               # the missile spawn, ECX its block
MOTION_NEW = 0x4DA000          # the motion record, ret 4
SET_POS = 0x4DA1D0             # the motion position setter, ret 0x10
SET_VEL = 0x4DA200             # the motion velocity setter, ret 0x14
STACKS = {UNIT_ROOM: 1, CELL_AT: 1, PATH_GET_X: 1, PATH_GET_Y: 1, BLOCKED_AT: 5,
          SKILL_GET: 1, LEVEL_GET: 1, SPAWN: 0, MOTION_NEW: 1, SET_POS: 4, SET_VEL: 5}
BLOCK_SIZE = 0x5C
SEED_LOW = 0x20
SEED_HIGH = 0x24
SOURCE_BLOCK = 0x2C            # the missile's path / data block pointer
DATA_X = 0xC                   # the data block's x
DATA_Y = 0x10                  # the data block's y
BLOCK_OWNER = 0x4              # block[+4]: the unit
BLOCK_ROW = 0x10               # block[+0x10]: the selected row index
BLOCK_X = 0x14                 # block[+0x14]: the spawn x
BLOCK_Y = 0x18                 # block[+0x18]: the spawn y
BLOCK_SKILL = 0x2C             # block[+0x2c]: the skill
BLOCK_LEVEL = 0x30             # block[+0x30]: the level
MOTION_RECORD = 0x5151         # the constant the motion_new hook answers with
MULT = 0x6AC690C5
M32 = 0xFFFFFFFF
TRIALS = 4
LIMIT = 400000
KEYS = ("calls", "seed", "esp", "eip")


def s32(value):
    """A dword read signed."""
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


def sign16(word):
    """The MOVSX of a 16-bit row word."""
    word &= 0xFFFF
    return word - 0x10000 if word >= 0x8000 else word


def seed_step(low, high):
    """One step of the missile's 64-bit seed: low * MULT + high."""
    total = (low & M32) * MULT + (high & M32)
    return total & M32, (total >> 32) & M32


def draw_inline(mag, seed):
    """One inlined trial draw: n = 2*mag+1; the seed steps unless n reads under one."""
    n = (2 * mag + 1) & M32
    if s32(n) < 1:
        return seed, 0
    seed = seed_step(*seed)
    if ((2 * mag) & n) == 0:                    # the power-of-two shape takes a mask
        return seed, seed[0] & ((n - 1) & M32)
    return seed, seed[0] % n


def draw_seed(seed, count):
    """One FUN_0045c3e0 call — the row randomisation — which the real code runs."""
    if s32(count) <= 0:
        return seed, 0
    seed = seed_step(*seed)
    if count & (count - 1) == 0:
        return seed, seed[0] & ((count - 1) & M32)
    return seed, seed[0] % (count & M32)


def row_fields(rows, index):
    """One row's (bound, speed, velocity); an index past the ends reads the zeros."""
    if 0 <= index < len(rows):
        return rows[index]
    return (0, 0, 0)


class Seq:
    """A scripted answer sequence that repeats its last word."""

    def __init__(self, values, default):
        self.values = list(values) if values else [default]

    def pop(self):
        return self.values.pop(0) if len(self.values) > 1 else self.values[0]


def expected_block(row_index, unit_value, skill, level, point_x, point_y):
    """The 0x5c-byte request the spawn is handed: flag 1 plus the case's fields."""
    block = bytearray(BLOCK_SIZE)
    struct.pack_into("<I", block, 0, 1)
    struct.pack_into("<I", block, BLOCK_OWNER, unit_value & M32)
    struct.pack_into("<I", block, BLOCK_ROW, row_index & M32)
    struct.pack_into("<I", block, BLOCK_X, point_x & M32)
    struct.pack_into("<I", block, BLOCK_Y, point_y & M32)
    struct.pack_into("<I", block, BLOCK_SKILL, skill & M32)
    struct.pack_into("<I", block, BLOCK_LEVEL, level & M32)
    return bytes(block)


def parse(case, mutation, rig):
    """The model: the recorded calls and the seed after the run."""
    (row, mag, unit_value, mtype, seed, rows, rooms, cells, blocked_at, spawns,
     skill, level, path_xy, data_xy, source_null, rows_null) = case
    events = []
    obj = rig.obj
    room_seq = Seq(rooms, 5)
    cell_seq = Seq(cells, 9)
    block_seq = Seq(blocked_at, 0)
    spawn_seq = Seq(spawns, 0xABC)

    def out():
        return {"calls": tuple(events), "seed": seed, "esp": None, "eip": None}

    count = len(rows)
    if mutation == "negative_row_runs" or s32(row) >= 0:
        if mutation == "ceiling_dropped" or s32(row) < count:
            if not (rows_null and (row * ROW_STRIDE) & M32 == 0):
                events.append(("unit_room", obj))       # the room gate
                if room_seq.pop() != 0:
                    selected = s32(row)
                    bound = sign16(row_fields(rows, selected & M32)[0])
                    if mutation == "bound_off_by_one" or s32(row) < bound:
                        seed, drawn = draw_seed(seed, (bound - selected + 1) & M32)
                        selected = (selected + drawn) & M32
                        if mutation != "post_draw_bounds_dropped":
                            if s32(selected) < 0 or s32(selected) >= count:
                                return out()
                    stale = mutation == "row_index_stale"
                    block_row = row if stale else selected
                    speed, vel = row_fields(rows, (row if stale else selected) & M32)[1:]
                    speed &= M32   # the memory words are unsigned; the stack sees them so
                    vel &= M32
                    events.append(("skill_get", obj))
                    events.append(("level_get", obj))
                    m2 = (mag * mag) & M32
                    for _ in range(3 if mutation == "trial_cap_shortened" else TRIALS):
                        seed, rx = draw_inline(mag, seed)
                        seed, ry = draw_inline(mag, seed)
                        jx = rx & M32 if mutation == "jitter_centre_dropped" \
                            else (rx - mag) & M32
                        jy = ry & M32 if mutation == "jitter_centre_dropped" \
                            else (ry - mag) & M32
                        total = (jx * jx + jy * jy) & M32
                        fails = total >= m2 if mutation == "circle_check_strict" \
                            else total > m2
                        if fails:
                            continue
                        direct = mtype in (2, 4, 5)
                        if mutation == "type_set_wrong":
                            direct = mtype in (2, 3)
                        point_x = point_y = 0
                        if not source_null:
                            if direct:
                                point_x, point_y = data_xy[0] & M32, data_xy[1] & M32
                            else:
                                events.append(("path_x", rig.source))
                                events.append(("path_y", rig.source))
                                point_x = path_xy[0] & M32
                                point_y = path_xy[1] & M32
                        target = ((jx + point_x) & M32, (jy + point_y) & M32)
                        events.append(("unit_room", obj))
                        room_answer = room_seq.pop()
                        events.append(("cell", room_answer, *target))
                        cell = cell_seq.pop()
                        if cell != 0 or mutation == "cell_zero_not_fatal":
                            events.append(("blocked", cell, *target, 0, 1))
                            if mutation == "blocked_ignored" or block_seq.pop() == 0:
                                spawn_answer = spawn_seq.pop()
                                events.append((
                                    "spawn",
                                    expected_block(block_row, unit_value, skill, level,
                                                   *target)))
                                if spawn_answer != 0 or mutation == "spawn_result_ignored":
                                    events.append(("motion_new", spawn_answer))
                                    if mag == 6 and mutation != "magnitude_scaling_dropped":
                                        speed = (speed * 2) & M32
                                        vel = ((-vel) * 2) & M32
                                    elif mutation == "vel_sign_dropped":
                                        vel = vel & M32
                                    else:
                                        vel = (-vel) & M32
                                    events.append(("set_pos", spawn_answer, 0, 0, speed))
                                    events.append(("set_vel", spawn_answer, 0, 0, vel, 1))
                                    return out()
    return out()


class Rig:
    """The emulated game with the Missiles.txt table, the row array and the
    missile block installed; every helper hooked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        self.events = []
        self.seqs = {}
        self.table = machine.alloc(0xC00)               # zeroed: out-of-range rows read 0
        machine.w32(ROW_TABLE, self.table)
        self.rows = machine.alloc(16 * ROW_STRIDE)
        self.obj = machine.alloc(0x40)
        self.source = machine.alloc(0x40)
        for addr, handler, nstack in ((UNIT_ROOM, self.on_unit_room, 1),
                                      (CELL_AT, self.on_cell, 1),
                                      (PATH_GET_X, self.on_path_x, 1),
                                      (PATH_GET_Y, self.on_path_y, 1),
                                      (BLOCKED_AT, self.on_blocked, 5),
                                      (SKILL_GET, self.on_skill, 1),
                                      (LEVEL_GET, self.on_level, 1),
                                      (SPAWN, self.on_spawn, 0),
                                      (MOTION_NEW, self.on_motion_new, 1),
                                      (SET_POS, self.on_set_pos, 4),
                                      (SET_VEL, self.on_set_vel, 5)):
            machine.hook(addr, handler, nstack)
        self.sp_init = emu.STACK + emu.STACK_SIZE - 0x1000

    def install(self, case):
        (row, mag, unit_value, mtype, seed, rows, rooms, cells, blocked_at, spawns,
         skill, level, path_xy, data_xy, source_null, rows_null) = case
        machine = self.machine
        machine.mu.mem_write(self.rows, bytes(16 * ROW_STRIDE))
        for index, (bound, speed, vel) in enumerate(rows):
            machine.mu.mem_write(self.rows + index * ROW_STRIDE + FIELD_BOUND,
                                 struct.pack("<H", bound & 0xFFFF))
            machine.w32(self.rows + index * ROW_STRIDE + FIELD_SPEED, speed)
            machine.w32(self.rows + index * ROW_STRIDE + FIELD_VEL, vel)
        machine.w32(self.table + ROW_BASE, 0 if rows_null else self.rows)
        machine.w32(self.table + ROW_COUNT, len(rows))
        machine.mu.mem_write(self.obj, bytes(0x40))
        machine.w32(self.obj, mtype)
        machine.w32(self.obj + SEED_LOW, seed[0])
        machine.w32(self.obj + SEED_HIGH, seed[1])
        machine.mu.mem_write(self.source, bytes(0x40))
        if not source_null:
            machine.w32(self.obj + SOURCE_BLOCK, self.source)
            if mtype in (2, 4, 5):
                machine.w32(self.source + DATA_X, data_xy[0])
                machine.w32(self.source + DATA_Y, data_xy[1])
        self.seqs = {"unit_room": Seq(rooms, 5), "cell": Seq(cells, 9),
                     "path_x": Seq([path_xy[0]], 11), "path_y": Seq([path_xy[1]], 13),
                     "skill": Seq([skill], 3), "level": Seq([level], 7),
                     "blocked_at": Seq(blocked_at, 0), "spawn": Seq(spawns, 0xABC)}
        self.events = []

    def run(self, case):
        machine = self.machine
        self.install(case)
        machine.call(FUNC, case[0], case[1], ecx=case[2], edx=self.obj, limit=LIMIT)
        return {"calls": tuple(self.events),
                "seed": (machine.r32(self.obj + SEED_LOW),
                         machine.r32(self.obj + SEED_HIGH)),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP)}

    # the hook callbacks, one per callee
    def on_unit_room(self, machine):
        self.events.append(("unit_room", machine.arg(0)))
        return self.seqs["unit_room"].pop()

    def on_cell(self, machine):
        mu = machine.mu
        self.events.append(("cell", mu.reg_read(UC_X86_REG_ECX),
                            mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return self.seqs["cell"].pop()

    def on_path_x(self, machine):
        self.events.append(("path_x", machine.arg(0)))
        return self.seqs["path_x"].pop()

    def on_path_y(self, machine):
        self.events.append(("path_y", machine.arg(0)))
        return self.seqs["path_y"].pop()

    def on_blocked(self, machine):
        self.events.append(("blocked", machine.arg(0), machine.arg(1), machine.arg(2),
                            machine.arg(3), machine.arg(4)))
        return self.seqs["blocked_at"].pop()

    def on_skill(self, machine):
        self.events.append(("skill_get", machine.arg(0)))
        return self.seqs["skill"].pop()

    def on_level(self, machine):
        self.events.append(("level_get", machine.arg(0)))
        return self.seqs["level"].pop()

    def on_spawn(self, machine):
        block = machine.read(machine.mu.reg_read(UC_X86_REG_ECX), BLOCK_SIZE)
        self.events.append(("spawn", bytes(block)))
        return self.seqs["spawn"].pop()

    def on_motion_new(self, machine):
        self.events.append(("motion_new", machine.arg(0)))
        return MOTION_RECORD

    def on_set_pos(self, machine):
        self.events.append(("set_pos", machine.arg(0), machine.arg(1),
                            machine.arg(2), machine.arg(3)))
        return 0

    def on_set_vel(self, machine):
        self.events.append(("set_vel", machine.arg(0), machine.arg(1), machine.arg(2),
                            machine.arg(3), machine.arg(4)))
        return 0


def case(row=0, mag=4, unit_value=0x210000, mtype=3, seed=(0x12345678, 0x9ABCDEF0),
         rows=((0, 7, -9),), rooms=None, cells=None, blocked_at=None, spawns=None,
         skill=3, level=7, path_xy=(11, 13), data_xy=(40, 50), source_null=False,
         rows_null=False):
    """One call: the row and the magnitude on the stack, the rest scripted."""
    return (row & M32, mag & M32, unit_value & M32, mtype, seed, tuple(rows), rooms,
            cells, blocked_at, spawns, skill, level, path_xy, data_xy, source_null,
            rows_null)


CLAIMS = (
    "negative_row_runs",         # a negative row still runs the body
    "bound_off_by_one",          # the row equal to its bound still randomises
    "post_draw_bounds_dropped",  # the drawn row skips both range checks
    "trial_cap_shortened",       # three trials instead of four
    "circle_check_strict",       # the jitter must stay strictly inside the circle
    "jitter_centre_dropped",     # the draw lands without losing the magnitude
    "cell_zero_not_fatal",       # a null cell still tests the point as blocked
    "blocked_ignored",           # the blocked answer is lost on the way out
    "spawn_result_ignored",      # a zero spawn answer still starts the motion
    "magnitude_scaling_dropped", # mag 6 no longer doubles the motion words
    "vel_sign_dropped",          # the velocity word goes out positive
    "row_index_stale",           # the block and the motion keep the original row
)


def fixed_cases():
    """Every gate, both position sources, the randomisation and the trial loop."""
    return [
        ("basic_path_spawn", case()),                       # a plain type-3 spawn, mag 4
        ("magnitude_six_scaled", case(mag=6, rows=((0, 3, 4),))),   # the doubled words
        ("zero_magnitude_zero_jitter", case(mag=0)),        # the mask draw, n = 1
        ("negative_magnitude_no_draws", case(mag=-2, seed=(0x12345678, 0x9ABCDEF0))),
        ("wrapped_huge_magnitude", case(mag=0x7FFFFFFF)),   # the wrapped squares
        ("row_below_floor", case(row=-1, rows=((9, 5, -6), (2, 3, 4), (0, 1, 2)))),
        ("row_past_ceiling", case(row=3, rows=((0, 7, -9), (1, 8, -8), (2, 9, -7)))),
        ("row_equals_bound", case(row=1, rows=((0, 7, -9), (1, 8, -8), (0, 1, 2)))),
        ("randomized_row_advances", case(rows=((4, 5, -6), (4, 7, 8), (2, 3, 4)))),
        ("drawn_row_out_of_range", case(rows=((8, 5, -6), (4, 7, 8), (2, 3, 4)))),
        ("blocked_first_then_free", case(mag=0, blocked_at=(1, 0))),
        ("null_cell_trial_skipped", case(mag=0, cells=(0, 9))),
        ("spawn_fails_three_trials", case(mag=0, spawns=(0, 0, 0, 0xDEF))),
        ("direct_type_data_block", case(mtype=2, data_xy=(60, -70))),
        ("null_source_reads_zero", case(source_null=True)),
        ("unit_room_gate_zero", case(rooms=(0,))),
    ]


def random_case(rng):
    """Random rows, magnitudes, missile types, seeds and answer sequences."""
    count = rng.randrange(1, 4)
    rows = tuple((rng.choice([0, 0, rng.randrange(0, 8)]),
                  rng.randrange(-8, 8), rng.randrange(-8, 8)) for _ in range(count))
    answers = {name: [rng.randrange(0, 4) for _ in range(rng.randrange(1, 3))]
               for name in ("rooms", "cells", "blocked_at")}
    spawn_pool = [rng.choice([0, rng.randrange(1, 0x10000)])
                  for _ in range(rng.randrange(1, 4))]
    mtype = rng.choice([1, 2, 3, 4, 5])
    return case(row=rng.randrange(-2, count + 1), mag=rng.choice([0, 1, 2, 3, 4, 6, 9, -2]),
                mtype=mtype, seed=(rng.getrandbits(32), rng.getrandbits(32)), rows=rows,
                rooms=answers["rooms"], cells=answers["cells"],
                blocked_at=answers["blocked_at"], spawns=spawn_pool,
                path_xy=(rng.randrange(0, 64), rng.randrange(0, 64)),
                data_xy=(rng.randrange(-64, 256), rng.randrange(-64, 256)),
                source_null=mtype in (1, 3) and rng.randrange(4) == 0)


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if isinstance(got, tuple) and isinstance(want, tuple) and len(got) > 8:
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"call {index}: got={left!r} want={right!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append((f"random_{len(cases)}", random_case(rng)))
    for number, (name, spec) in enumerate(cases):
        got = rig.run(spec)
        want = parse(spec, mutation, rig)
        want["esp"] = rig.sp_init
        for key in KEYS:
            if want[key] is not None and got[key] != want[key]:
                return (f"case {number} {name} FUN_{FUNC:08x}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} {name} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261221)
    parser.add_argument("--count", type=int, default=96)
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for "
          f"FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in CLAIMS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(CLAIMS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()