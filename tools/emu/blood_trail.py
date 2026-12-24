# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004af890 on game.exe 1.14d, against a model written from its disassembly.

    cd tools/emu
    .venv/bin/python blood_trail.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004af890

The blood-trail drops of a bleeding monster (collision.md "Bleeding monsters'
blood-trail missiles"). `FUN_004af890(unit, count, flag)` takes the unit in
ECX, how many missiles to drop by default in EDX and one stack dword, and ends
in `RET 0x4`.

Three gates stand in front. With the flag nonzero the unit's seed advances once
and the call stops unless `low' % 25 == 0`. A monster (unit+0 == 1) in mode 3
advances it again and stops unless `low' % 3 == 0`. Then stat 0x8c replaces the
count when it answers nonzero, and the unit's MonStats / MonStats2 rows have to
carry a bleed byte above zero.

Each drop advances the seed once more for a slot: `(low' + low'/7 + (dir >> 3)
- 3) & 7` when the unit has a path and a direction byte, `low' & 7` otherwise.
From that slot upward, wrapping, the first of seven cells for which
`FUN_0064cb30(room, x+dx, y+dy, 1)` answers zero in its low word takes the
missile; a scan that runs out abandons the drops left. The missile id is
`0x12 + roll`, the roll a seed draw below twice the bleed byte.

## The oracle

The oracle drives game.exe's own code against a unit block, a path block and a
fake excel block behind game.exe's pointer at `0x744304`, so the MonStats and
MonStats2 row lookups run for real. It hooks the eight calls outside the unit
and the data: the stat getter, the path's velocity, the direction byte, the
room, the two path coordinates, the collision mask test and the missile maker.
The two seed tables at `0x6da610` and `0x6da5f0` are read from the binary and
compared with the model's copies at startup.

The model recomputes the seed bumps, the three gates, the slot, the scan, the
roll and the missile arguments, and predicts the event list, the seed pair at
unit+0x20 / unit+0x24, EAX and the ESP a `RET 0x4` leaves. Cases cover both
seed gates on either side of their remainder, the stat override, each row bound
in both directions, the bleed byte at zero, a count of zero and of several,
both slot formulas, the direction byte's shift, each of the eight offsets, the
scan running out, the collision answer in both words, the roll for a power of
two and for an odd bleed, and all three unit types that read the path's raw
words. `--inc FILE` writes what game.exe did for tests/test_blood_trail.cpp: the unit's mode, its bleed byte, seed, count, flag,
stat 0x8c, whether it moves, its facing and the walls round it (a bit a slot); then each drop's x, y and missile id, and
the seed after. `--mutation-check` plants one defect at a time in the model, and
`CLAIMS` lists them.

The port is `blood_trail` (components/game/monster_shows.cpp).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EAX, \
    UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4AF890
NAME = "monster_blood_trail"

MASK = 0xFFFFFFFF
EXCEL = 0x744304                     # the pointer to game.exe's data block
MONSTATS_TABLE, MONSTATS_COUNT = 0xA78, 0xA80
MONSTATS2_TABLE, MONSTATS2_COUNT = 0xA90, 0xA98
MONSTATS_STRIDE, MONSTATS2_STRIDE = 0x1A8, 0x134
MON_STATS2_ROW, BY_BLEED = 0x18, 0x11D

STAT_BLOOD = 0x8C                    # the stat the count comes from
LCG = 0x6AC690C5
MAGIC_25, MAGIC_3, MAGIC_7 = 0x51EB851F, 0xAAAAAAAB, 0x24924925
OFFSETS_X = (0, -1, -2, -1, 0, 1, 2, 1)
OFFSETS_Y = (2, 1, 0, -1, -2, -1, 0, 1)
OFF_X, OFF_Y = 0x6DA610, 0x6DA5F0
MISSILE_BLOOD = 0x12

UNIT_TYPE, UNIT_CLASS, UNIT_MODE = 0x0, 0x4, 0x10
SEED_LO, SEED_HI, UNIT_PATH = 0x20, 0x24, 0x2C
PATH_X, PATH_Y = 0xC, 0x10

STAT_GET, HAS_PATH, DIRECTION_GET = 0x625500, 0x6486C0, 0x620100
ROOM_GET, PATH_X_GET, PATH_Y_GET = 0x620BB0, 0x6488C0, 0x648900
BLOCKED_AT, MISSILE_AT = 0x64CB30, 0x4CDBA0

ROW_COUNT = 0x250
CALL_LIMIT = 400_000
MODEL_DROP_LIMIT = 20_000
ESP_AFTER_RET = emu.STACK + emu.STACK_SIZE - 0x1000


REGISTERS = {"ECX": UC_X86_REG_ECX, "EDX": UC_X86_REG_EDX}


def _u32(value):
    return value & MASK


def _s32(value):
    value &= MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def _s16(value):
    """MOVSX of a word (0x4af959): the MonStats2 row index is signed."""
    value &= 0xFFFF
    return value - 0x10000 if value >= 0x8000 else value


def _mod25(value):
    """0x4af8bb..0x4af8cb: the 0x51eb851f multiply-high, shifted 35, times 25."""
    return _u32(value - (((value * MAGIC_25) >> 35) * 25))


def _mod3(value):
    """0x4af8fa..0x4af909: the 0xaaaaaaab multiply-high, halved, times 3."""
    return _u32(value - ((((value * MAGIC_3) >> 32) >> 1) * 3))


def _seed_and_seventh(value):
    """0x4af9dd..0x4af9ea leaves EAX holding value + floor(value / 7), through
    the 0x24924925 multiply-high with the add fix-up."""
    high = (value * MAGIC_7) >> 32
    half = _u32(_u32(value - high) >> 1)
    return _u32((_u32(half + high) >> 2) + value)


def _bump(seed):
    """The game's seed step: the low word takes low * LCG + high, the high word
    the carry (0x4af8a3..0x4af8b8 and its six copies)."""
    total = seed[0] * LCG + seed[1]
    return (_u32(total), _u32(total >> 32))


def _reg(e, name):
    return _u32(e.mu.reg_read(REGISTERS[name]))


class CaseFailure(Exception):
    """One case that does not match the model."""


class IncompleteRun(RuntimeError):
    """The target or the model stopped before finishing the case."""


def build(seed, **overrides):
    """One case: the unit, its rows, and the answers of the eight hooked calls."""
    rng = random.Random(seed)
    cfg = {"type": rng.choice((0, 1, 1, 2, 3, 4, 5, 6, 0xFFFFFFFF)),
           "mode": rng.choice((0, 1, 2, 3, 3, 4, 11, 0x7FFFFFFF)),
           "cls": rng.choice((0, 1, 2, 0x10, ROW_COUNT - 1, ROW_COUNT,
                              0x7FFFFFFF, -1)),
           "stats2_row": rng.choice((0, 1, 5, 0x7FFF, 0x8000, ROW_COUNT - 1,
                                     ROW_COUNT, -1)),
           "bleed": rng.choice((0, 1, 2, 3, 4, 7, 8, 255)),
           "seed_lo": rng.getrandbits(32), "seed_hi": rng.getrandbits(32),
           "count": rng.choice((0, 1, 1, 2, 3, 5, -1, 0x7FFFFFFF)),
           "flag": rng.choice((0, 0, 0, 1, 0x80000000)),
           "stat": rng.choice((0, 0, 0, 1, 2, 5, 0x80000000)),
           "stats2_base": True,
           "has_path": rng.choice((True, True, False)),
           "direction": rng.choice((0, 7, 8, 23, 255, 0x80)),
           "room": rng.getrandbits(32) & ~0xF,
           "path": rng.choice((True, True, True, False)),
           "raw_x": rng.choice((0, 100, 0xFFFF, 0x80000000)),
           "raw_y": rng.choice((0, 100, 0xFFFF, 0x80000000)),
           "path_x": rng.choice((0, 100, 0xFFFF, 0x80000000)),
           "path_y": rng.choice((0, 100, 0xFFFF, 0x80000000)),
           "row_count": ROW_COUNT, "blocked": (), "eax": rng.getrandbits(32)}
    cfg.update(overrides)
    if _s32(cfg["type"]) in (2, 4, 5):
        cfg["path"] = True       # 0x4afa57 reads the path's words with no null test
    return cfg


class Rig:
    """One emulator for many runs. The unit, the path and the excel block are
    the oracle's; the row lookups, the seed step, the slot arithmetic and the
    scan are game.exe's."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.cfg = None
        for table, values in ((OFF_X, OFFSETS_X), (OFF_Y, OFFSETS_Y)):
            found = tuple(machine.s32(table + 4 * i) for i in range(8))
            if found != values:
                raise CaseFailure(f"the table at {table:x} reads {found}")
        self.unit = machine.alloc(0x200)
        self.path = machine.alloc(0x200)
        self.excel = machine.alloc(0xC00)
        self.stats = machine.alloc(ROW_COUNT * MONSTATS_STRIDE)
        self.stats2 = machine.alloc(ROW_COUNT * MONSTATS2_STRIDE)
        machine.w32(EXCEL, self.excel)
        machine.w32(self.excel + MONSTATS_TABLE, self.stats)
        machine.w32(self.excel + MONSTATS2_TABLE, self.stats2)
        machine.hook(STAT_GET, self.stat, 3)
        machine.hook(HAS_PATH, self.has_path, 1)
        machine.hook(DIRECTION_GET, self.direction, 1)
        machine.hook(ROOM_GET, self.room, 1)
        machine.hook(PATH_X_GET, self.path_x, 1)
        machine.hook(PATH_Y_GET, self.path_y, 1)
        machine.hook(BLOCKED_AT, self.blocked, 4)
        machine.hook(MISSILE_AT, self.missile, 4)

    def stat(self, e):
        self.events.append(("stat", _u32(e.arg(0)), _u32(e.arg(1))))
        return _u32(self.cfg["stat"])

    def has_path(self, e):
        self.events.append(("velocity", _u32(e.arg(0))))
        return 1 if self.cfg["has_path"] else 0

    def direction(self, e):
        self.events.append(("direction", _u32(e.arg(0))))
        return self.cfg["direction"]

    def room(self, e):
        self.events.append(("room", _u32(e.arg(0))))
        return _u32(self.cfg["room"])

    def path_x(self, e):
        self.events.append(("path_x", _u32(e.arg(0))))
        return _u32(self.cfg["path_x"])

    def path_y(self, e):
        self.events.append(("path_y", _u32(e.arg(0))))
        return _u32(self.cfg["path_y"])

    def blocked(self, e):
        point = (_u32(e.arg(1)), _u32(e.arg(2)))
        self.events.append(("blocked", _u32(e.arg(0)), point[0], point[1],
                            _u32(e.arg(3))))
        if point in self.cfg["blocked"]:
            return 0x1234
        if point in self.cfg.get("high_only", ()):
            return 0x10000
        return 0

    def missile(self, e):
        self.events.append(("missile", _reg(e, "ECX"), _reg(e, "EDX"),
                            _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2)),
                            _u32(e.arg(3))))
        return 0x5151

    def prepare(self, cfg):
        self.cfg = cfg
        self.events = []
        m = self.machine
        cfg["unit"] = self.unit
        cfg["path"] = self.path if cfg["path"] else 0
        cfg["stats2_base"] = self.stats2 if cfg["stats2_base"] else 0
        m.w32(self.excel + MONSTATS_COUNT, _u32(cfg["row_count"]))
        m.w32(self.excel + MONSTATS2_TABLE, cfg["stats2_base"])
        m.w32(self.excel + MONSTATS2_COUNT, _u32(ROW_COUNT))
        m.w32(self.unit + UNIT_TYPE, _u32(cfg["type"]))
        m.w32(self.unit + UNIT_CLASS, _u32(cfg["cls"]))
        m.w32(self.unit + UNIT_MODE, _u32(cfg["mode"]))
        m.w32(self.unit + SEED_LO, _u32(cfg["seed_lo"]))
        m.w32(self.unit + SEED_HI, _u32(cfg["seed_hi"]))
        m.w32(self.unit + UNIT_PATH, cfg["path"])
        row, index = _u32(cfg["cls"]), _u32(cfg["stats2_row"])
        if row < cfg["row_count"]:
            m.mu.mem_write(self.stats + row * MONSTATS_STRIDE + MON_STATS2_ROW,
                           struct.pack("<H", index & 0xFFFF))
        base = cfg["stats2_base"]
        if base and index < ROW_COUNT:
            m.mu.mem_write(base + index * MONSTATS2_STRIDE + BY_BLEED,
                           bytes([cfg["bleed"] & 0xFF]))
        m.w32(self.path + PATH_X, _u32(cfg["raw_x"]))
        m.w32(self.path + PATH_Y, _u32(cfg["raw_y"]))

    def run(self, cfg):
        self.prepare(cfg)
        self.machine.call(FUNC, cfg["flag"], ecx=cfg["unit"], edx=cfg["count"],
                          limit=CALL_LIMIT, regs={"eax": cfg["eax"]})
        m = self.machine
        return {"events": list(self.events),
                "eax": _u32(m.mu.reg_read(UC_X86_REG_EAX)),
                "esp": _u32(m.mu.reg_read(UC_X86_REG_ESP)),
                "eip": _u32(m.mu.reg_read(UC_X86_REG_EIP)),
                "seed": (m.r32(self.unit + SEED_LO), m.r32(self.unit + SEED_HI))}


def model(cfg, claim=None):
    """What the function should do, from the disassembly and the case only."""
    events = []
    seed = [_u32(cfg["seed_lo"]), _u32(cfg["seed_hi"])]
    eax = _u32(cfg["eax"])
    kind = _s32(cfg["type"])

    def done(answer):
        return {"events": list(events), "eax": _u32(answer), "seed": tuple(seed),
                "esp": ESP_AFTER_RET, "eip": emu.RET_MAGIC}

    def position():
        """0x4afa33: types 2, 4 and 5 read the path's raw words, the rest ask
        for the two coordinates and a missing path gives 0."""
        if kind in (2, 4, 5):
            return _u32(cfg["raw_x"]), _u32(cfg["raw_y"])
        if cfg["path"] == 0:
            return 0, 0
        events.append(("path_x", cfg["path"]))
        events.append(("path_y", cfg["path"]))
        return _u32(cfg["path_x"]), _u32(cfg["path_y"])

    # 0x4af896: the throttle, then the hit-stagger gate.
    if _s32(cfg["flag"]) != 0 and claim != "throttle_is_skipped":
        seed = list(_bump(seed))
        eax = _u32(seed[0] * MAGIC_25)
        if _mod25(seed[0]) != 0 and claim != "throttle_passes_on_any":
            return done(eax)
    if claim != "stagger_is_skipped" and _u32(cfg["type"]) == 1 \
            and _u32(cfg["mode"]) == 3:
        seed = list(_bump(seed))
        eax = _u32(seed[0] * MAGIC_3)
        if _mod3(seed[0]) != 0 and claim != "stagger_passes_on_any":
            return done(eax)

    # 0x4af911: stat 0x8c replaces the count when it answers.
    events.append(("stat", cfg["unit"], STAT_BLOOD))
    stat = _u32(cfg["stat"])
    count = stat if stat != 0 and claim != "stat_is_ignored" else _s32(cfg["count"])

    # 0x4af928: the class, then the MonStats2 row, then the bleed byte.
    cls = _s32(cfg["cls"])
    if cls < 0 or (cls >= cfg["row_count"] and claim != "class_bound_is_open"):
        return done(cls)
    row = _s16(cfg["stats2_row"])
    if row < 0 or (row >= ROW_COUNT and claim != "row_bound_is_open"):
        return done(row)
    pointer = _u32(cfg["stats2_base"] + row * MONSTATS2_STRIDE)
    if pointer == 0:
        return done(pointer)
    bleed = cfg["bleed"] & 0xFF
    if bleed == 0 and claim != "bleed_gate_is_open":
        return done(pointer)
    if _s32(count) <= 0 and claim != "count_gate_is_open":
        return done(pointer)

    # 0x4af9a7: one drop at a time.
    drops = 0
    while True:
        if drops >= MODEL_DROP_LIMIT:
            raise IncompleteRun(f"model drop work limit reached after {drops} drops")
        events.append(("velocity", cfg["path"]))
        walking = cfg["has_path"] and claim != "slot_ignores_the_path"
        if walking:
            events.append(("direction", cfg["unit"]))
        seed = list(_bump(seed))
        if walking:
            shift = 3 if claim != "direction_shift_is_two" else 2
            slot = _u32(_seed_and_seventh(seed[0])
                        + (_u32(cfg["direction"]) >> shift) - 3) & 7
        else:
            slot = seed[0] & 7
        events.append(("room", cfg["unit"]))
        start, held = slot, (slot - 1) & 7
        direction = slot
        while True:
            x, y = position()
            dx = _u32(x + OFFSETS_X[direction])
            dy = _u32(y + OFFSETS_Y[direction])
            events.append(("blocked", cfg["room"], dx, dy, 1))
            hit = (dx, dy) in cfg["blocked"]
            if (not hit or claim == "blocked_answer_is_inverted") \
                    and claim != "blocked_is_never_checked":
                break
            direction = (direction + 1) & 7
            if direction == (start if claim == "scan_stop_is_the_start" else held):
                return done(direction)
        wide = _u32(2 * bleed) if claim != "roll_is_the_bleed_byte" else _u32(bleed)
        if wide == 0:
            roll = 0
        elif wide & (wide - 1) == 0 or claim == "roll_always_masks":
            seed = list(_bump(seed))
            roll = seed[0] & (wide if claim == "roll_mask_is_the_wide"
                              else wide - 1)
        else:
            seed = list(_bump(seed))
            roll = seed[0] % wide
        events.append(("missile", cfg["unit"], _u32(MISSILE_BLOOD + roll), dy, dx,
                       0, 1) if claim == "missile_order_is_swapped" else
                      ("missile", cfg["unit"],
                       _u32(MISSILE_BLOOD if claim == "missile_id_is_fixed"
                            else MISSILE_BLOOD + roll), dx, dy, 0, 1))
        drops += 1
        eax = drops
        if drops >= _s32(count):
            return done(eax)


def verify(rig, cfg, machine, claim=None):
    """Run one case and compare the run with the model, field by field."""
    got = rig.run(cfg)
    if got["eip"] != emu.RET_MAGIC:
        raise IncompleteRun(f"target did not return: eip=0x{got['eip']:08x}")
    want = model(cfg, claim)
    for key in ("events", "seed", "eax", "esp", "eip"):
        if got[key] != want[key]:
            raise CaseFailure(f"{_describe(key, got[key], want[key])}")


def _describe(key, got, want):
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"events[{i}]: got={left!r} want={right!r}"
        return f"events: count got={len(got)} want={len(want)}"
    if isinstance(got, int):
        return f"{key}: got=0x{got:08x} want=0x{want:08x}"
    return f"{key}: got={got!r} want={want!r}"


FIXED = (
    ("plain_drop", dict(cls=1, stats2_row=2, bleed=4, seed_lo=7, seed_hi=0,
                        count=1, flag=0, stat=0, has_path=False, room=0x400,
                        path=False, blocked=())),
    ("three_drops", dict(cls=1, stats2_row=2, bleed=3, seed_lo=0x1234, seed_hi=0,
                         count=3, flag=0, stat=0, has_path=False, room=0x400,
                         path=False)),
    ("throttle_pass", dict(type=0, mode=0, cls=1, stats2_row=2, bleed=2,
                           seed_lo=120, seed_hi=0, count=1, flag=1, stat=0,
                           has_path=False, path=False)),
    ("throttle_stop", dict(type=0, mode=0, cls=1, stats2_row=2, bleed=2,
                           seed_lo=1, seed_hi=0, count=1, flag=1, stat=0,
                           has_path=False, path=False)),
    ("throttle_carry", dict(type=0, mode=0, cls=1, stats2_row=2, bleed=2,
                            seed_lo=0xFFFFFFF0, seed_hi=0xFFFFFFFF, count=1,
                            flag=1, stat=0, has_path=False, path=False)),
    ("stagger_pass", dict(type=1, mode=3, cls=1, stats2_row=2, bleed=2,
                          seed_lo=73, seed_hi=0, count=1, flag=1, stat=0,
                          has_path=False, path=False)),
    ("stagger_stop", dict(type=1, mode=3, cls=1, stats2_row=2, bleed=2,
                          seed_lo=13, seed_hi=0, count=1, flag=1, stat=0,
                          has_path=False, path=False)),
    ("stagger_alone", dict(type=1, mode=3, cls=1, stats2_row=2, bleed=2,
                           seed_lo=1, seed_hi=0, count=1, flag=0, stat=0,
                           has_path=False, path=False)),
    ("stagger_other_mode", dict(type=1, mode=4, cls=1, stats2_row=2, bleed=2,
                                seed_lo=7, seed_hi=0, count=1, flag=0, stat=0,
                                has_path=False, path=False)),
    ("stat_overrides", dict(type=0, mode=0, cls=1, stats2_row=2, bleed=2,
                            seed_lo=9, seed_hi=0, count=1, flag=0, stat=3,
                            has_path=False, path=False)),
    ("class_negative", dict(type=0, mode=0, cls=-1, stats2_row=2, bleed=2,
                            count=1, flag=0, stat=0, has_path=False, path=False)),
    ("class_past_the_end", dict(type=0, mode=0, cls=ROW_COUNT, stats2_row=2,
                                bleed=2, count=1, flag=0, stat=0,
                                has_path=False, path=False)),
    ("row_negative", dict(type=0, mode=0, cls=1, stats2_row=-1, bleed=2,
                          count=1, flag=0, stat=0, has_path=False, path=False)),
    ("row_past_the_end", dict(type=0, mode=0, cls=1, stats2_row=ROW_COUNT,
                              bleed=2, count=1, flag=0, stat=0,
                              has_path=False, path=False)),
    ("row_table_missing", dict(type=0, mode=0, cls=1, stats2_row=0, bleed=2,
                               stats2_base=False, count=1, flag=0, stat=0,
                               has_path=False, path=False)),
    ("bleed_zero", dict(type=0, mode=0, cls=1, stats2_row=2, bleed=0, count=1,
                        flag=0, stat=0, has_path=False, path=False)),
    ("count_zero", dict(type=0, mode=0, cls=1, stats2_row=2, bleed=2, count=0,
                        flag=0, stat=0, has_path=False, path=False)),
    ("count_negative", dict(type=0, mode=0, cls=1, stats2_row=2, bleed=2,
                            count=-4, flag=0, stat=0, has_path=False,
                            path=False)),
    ("slot_from_the_path", dict(cls=1, stats2_row=2, bleed=2, seed_lo=0x90,
                                seed_hi=1, count=2, flag=0, stat=0,
                                has_path=True, direction=0x78, path=True,
                                raw_x=500, raw_y=500)),
    ("slot_from_the_seed", dict(cls=1, stats2_row=2, bleed=2, seed_lo=0x90,
                                seed_hi=0, count=2, flag=0, stat=0,
                                has_path=False, path=False)),
    ("slot_no_path_block", dict(type=1, cls=1, stats2_row=2, bleed=2,
                                seed_lo=0x11, seed_hi=0, count=1, flag=0,
                                stat=0, has_path=True, direction=8, path=False)),
    ("slot_direction_shift", dict(cls=1, stats2_row=2, bleed=2, seed_lo=5,
                                  seed_hi=0, count=1, flag=0, stat=0,
                                  has_path=True, direction=255, path=True,
                                  raw_x=100, raw_y=100)),
    ("scan_blocked_once", dict(type=0, mode=0, cls=1, stats2_row=2, bleed=2,
                               seed_lo=3, seed_hi=0, count=1, flag=0, stat=0,
                               has_path=False, path=True, path_x=100,
                               path_y=100,
                               blocked=((100 + OFFSETS_X[7],
                                         100 + OFFSETS_Y[7]),))),
    ("high_bits_are_clear", dict(type=0, mode=0, cls=1, stats2_row=2, bleed=2,
                                 seed_lo=3, seed_hi=0, count=1, flag=0, stat=0,
                                 has_path=False, path=True, path_x=100,
                                 path_y=100, high_only=((100 + OFFSETS_X[7],
                                                         100 + OFFSETS_Y[7]),))),
    ("scan_runs_out", dict(type=0, cls=1, stats2_row=2, bleed=2, seed_lo=3,
                           seed_hi=0, count=2, flag=0, stat=0, has_path=False,
                           path=True, path_x=100, path_y=100,
                           blocked=tuple((100 + OFFSETS_X[i],
                                          100 + OFFSETS_Y[i])
                                         for i in range(8)))),
    ("roll_power_of_two", dict(cls=1, stats2_row=2, bleed=4, seed_lo=0x77,
                               seed_hi=0, count=1, flag=0, stat=0,
                               has_path=False, path=False)),
    ("roll_odd_bleed", dict(cls=1, stats2_row=2, bleed=3, seed_lo=0x77,
                            seed_hi=0, count=1, flag=0, stat=0,
                            has_path=False, path=False)),
    ("roll_bleed_one", dict(cls=1, stats2_row=2, bleed=1, seed_lo=0x77,
                            seed_hi=0, count=1, flag=0, stat=0,
                            has_path=False, path=False)),
    ("raw_words_type_two", dict(type=2, cls=1, stats2_row=2, bleed=2,
                                seed_lo=6, seed_hi=0, count=1, flag=0,
                                stat=0, has_path=True, direction=16,
                                path=True, raw_x=0x1F0, raw_y=0x2B0)),
    ("raw_words_type_five", dict(type=5, cls=1, stats2_row=2, bleed=2,
                                 seed_lo=6, seed_hi=0, count=1, flag=0,
                                 stat=0, has_path=False, path=True,
                                 raw_x=0x1F0, raw_y=0x2B0)),
    ("asked_words_type_zero", dict(type=0, cls=1, stats2_row=2, bleed=2,
                                   seed_lo=6, seed_hi=0, count=1, flag=0,
                                   stat=0, has_path=True, direction=8,
                                   path=True, path_x=0x30, path_y=0x40)),
    ("asked_words_type_three", dict(type=3, cls=1, stats2_row=2, bleed=2,
                                    seed_lo=6, seed_hi=0, count=1, flag=0,
                                    stat=0, has_path=False, path=True,
                                    path_x=0x30, path_y=0x40)),
    ("many_drops_one_cell", dict(type=0, cls=1, stats2_row=2, bleed=8,
                                 seed_lo=0x160, seed_hi=0xAB, count=5, flag=1,
                                 stat=0, has_path=False, path=True, path_x=100,
                                 path_y=100,
                                 blocked=((100 + OFFSETS_X[1],
                                           100 + OFFSETS_Y[1]),))),
)


CLAIMS = (
    "throttle_is_skipped",
    "throttle_passes_on_any",
    "stagger_is_skipped",
    "stagger_passes_on_any",
    "stat_is_ignored",
    "class_bound_is_open",
    "row_bound_is_open",
    "bleed_gate_is_open",
    "count_gate_is_open",
    "slot_ignores_the_path",
    "direction_shift_is_two",
    "blocked_answer_is_inverted",
    "blocked_is_never_checked",
    "scan_stop_is_the_start",
    "roll_is_the_bleed_byte",
    "roll_always_masks",
    "roll_mask_is_the_wide",
    "missile_order_is_swapped",
    "missile_id_is_fixed",
)


def write_cases(rig, path):
    """Monsters with a row, at (100, 100), over the walls of `blocked`."""
    rng = random.Random(7)
    out = "// Stock game.exe 1.14d; tools/emu/blood_trail.py --inc.\n// mode, bleed, seed, count, flag, stat, moves, facing, walls, { x, y, id }..., seed after\n"
    for number in range(160):
        walls = rng.choice((0, 0, rng.getrandbits(8), 0xFF))
        cfg = build(number, type=1, mode=rng.choice((1, 2, 3)), cls=1, stats2_row=1, bleed=rng.choice((0, 1, 2)), count=rng.choice((1, 1, 3, 5)), flag=number % 4 == 0,
                    stat=rng.choice((0, 0, 0, 2)), has_path=rng.choice((True, True, False)), direction=rng.choice((0, 7, 8, 23, 40, 63)), path=True, row_count=ROW_COUNT,
                    seed_hi=rng.getrandbits(31))
        cfg["path_x"] = cfg["path_y"] = 100
        cfg["blocked"] = {(100 + OFFSETS_X[slot], 100 + OFFSETS_Y[slot]) for slot in range(8) if walls >> slot & 1}
        got = rig.run(cfg)
        drops = " ".join("{ %d, %d, %d }," % (event[3] - 100, event[4] - 100, event[2]) for event in got["events"] if event[0] == "missile")
        out += "{ %d, %d, { %uu, %uu }, %d, %d, %d, %d, %d, %d, { %s }, { %uu, %uu } },\n" % (
            cfg["mode"], cfg["bleed"], cfg["seed_lo"], cfg["seed_hi"], cfg["count"], cfg["flag"], cfg["stat"], cfg["has_path"], cfg["direction"], walls, drops, *got["seed"])
    path.write_text(out, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=48)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--inc", type=Path)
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
    if args.inc:
        write_cases(rig, args.inc)
        return

    made = 0
    for name, overrides in FIXED:
        cfg = build(args.seed + made, **overrides)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        except IncompleteRun as err:
            raise SystemExit(f"fixed case {name}: incomplete emulation: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(args.seed + made)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        except IncompleteRun as err:
            raise SystemExit(f"random case {made}: incomplete emulation: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        try:
            for claim in CLAIMS:
                caught = False
                for index, (_label, overrides) in enumerate(FIXED):
                    cfg = build(args.seed + 900000 + index, **overrides)
                    try:
                        verify(rig, cfg, machine, claim=claim)
                    except CaseFailure:
                        caught = True
                        break
                probe = 0
                while not caught and probe < 60:
                    cfg = build(args.seed + 9000 + probe)
                    try:
                        verify(rig, cfg, machine, claim=claim)
                    except CaseFailure:
                        caught = True
                        break
                    probe += 1
                if not caught:
                    raise SystemExit(f"mutant {claim} was not caught")
                print(f"caught FUN_{FUNC:08x}.{claim}")
        except IncompleteRun as err:
            raise SystemExit(f"incomplete emulation during mutation check: {err}") from None
        print("mutants ok")


if __name__ == "__main__":
    main()