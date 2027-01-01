# SPDX-License-Identifier: GPL-3.0-or-later
r"""skill_target_point_search against game.exe (FUN_004c80d0).

    cd tools/emu
    (timeout 300 .venv/bin/python -u skill_target_point_search.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004c80d0

FUN_004c80d0 (skill-functions.md's table, line `FUN_004c80d0`: "EAX skill;
stack unit, level, &x, &y. Range: the +0x64 calc at the level ... A try counts
when FUN_0064e7b0 finds a spot ... After three misses a player (type 0) gets
the impossible voice; 0") takes EAX a skill id and four stack words - the
unit, the level, and two point addresses; RET 0x10. Its only caller is
FUN_004c83c0 at 0x4c8512 (SkillsBar.cpp).

Flow from the disassembly (0x4c80d0..0x4c8342):

- The skill gates on [[DAT_00744304] + 0xba0] signed: below it the record is
  [[+0xb98] + skill * 0x23c], and only its +0x64 word (a calc pointer) is
  ever read; a negative or past-the-end skill answers 0.
- The unit's own coordinates come from its type dispatch: types 2/4/5 read
  the dwords +0xc/+0x10 of its +0x2c pointer directly (null faults at
  0x4c8138), the others MOVZX words +2/+6 through FUN_006488c0/FUN_00648900,
  which run for real, or zero when that pointer is null.
- The range r is FUN_00646ca0(unit, skill, calc, level); the distance d is
  FUN_006417f0(unit, x, y) with anything under 2 taken as 1. Past the range
  the point is pulled back along the line: each coordinate becomes unit +
  (difference times r, truncated toward zero by IDIV, over d).
- Two clamped offsets follow: a = clamp(y - y0, -2..2) in slot [EBP+0xc],
  b = clamp(x0 - x, -2..2) at [EBP-0xc]. Three tries run against the base
  point, then that plus (a, b), then minus; each try resolves the unit to a
  cell (FUN_00620bb0) and room (FUN_00463740 on ECX/EDX with the try's y as
  its stack word), asks FUN_00620510(unit) for its size and calls
  FUN_0064e7b0(room, &point, size, 0x1c09, 1) - a zero answer fails the try.
  Otherwise FUN_0064d910(room-thing, y, x, the real pattern accessor
  FUN_00649180, 0x1c09): nonzero FAILS the try; only its zero goes on to
  FUN_00645910(x0, y0, x, y, room-thing, 0x804) whose nonzero answer is
  needed, then FUN_006417f0 again within r. A try that passes writes the
  point back through both addresses and answers 1.
- After three misses a type-0 unit gets FUN_004cb9c0(unit-in-ECX, 0x13) and
  everything answers 0.

Everything but the two coordinate getters and the pattern accessor runs
hooked and records its call; the scripted answer lists (range answers are a
single value, distance/spot/open/los per call, last repeating) drive every
branch. The observables are that event list, the final EAX, ESP and EIP,
both point words and the untouched fixtures. Nine mutants - the row size
0x23c, the calc read at +0x60, the distance floor 1 becoming 0, the pullback
dividing by the sign word, one clamped offset's bound 2 becoming 1, the try
counter's first branch inverted, the open check inverted, the los check
inverted and the voice row 0x13 becoming 0x12 - each diverge on a fixed case
(the self-check proves it) and are caught at the default count and at
`--count 1`. Checks game.exe only: d2d has no counterpart of this search yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import pefile

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu


MASK = 0xFFFFFFFF
SIGN = 1 << 31
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x4C80D0
STOCK_HEAD = b"\x55\x8b\xec"
G_STATE = 0x744304
TABLE_POINTER = 0xB98              # the Skills.txt table's base in the state block
ROW_COUNT_WORD = 0xBA0             # its row count, signed-compared against the skill
ROW_SIZE = 0x23C                   # a record's stride
CALC_WORD = 0x64                   # the only word of a record read: the calc pointer

RANGE_F = 0x646CA0                 # (unit, skill, calc, level) -> r; RET 0x10
DIST_F = 0x6417F0                  # (unit, x, y) -> d; RET 0xc
CELL_F = 0x620BB0                  # (unit) -> a cell word; RET 4
IN_ROOM_F = 0x463740               # fastcall ECX cell, EDX &point + one stack word; RET 4
SIZE_F = 0x620510                  # (unit) -> its size; RET 4
FIND_F = 0x64E7B0                  # (room-thing, &point, size, 0x1c09, 1); RET 0x14
PATTERN_F = 0x649180               # runs for real: [[unit+0x2c] + 0x48]; RET 4
OPEN_F = 0x64D910                  # (room-thing, y, x, pattern, 0x1c09); nonzero fails; RET 0x14
LOS_F = 0x645910                   # (x0, y0, x, y, room-thing, 0x804); RET 0x18
VOICE_F = 0x4CB9C0                 # fastcall: ECX the unit, EDX a row; no stack words
X_GET = 0x6488C0                   # MOVZX word +2; runs for real
Y_GET = 0x648900                   # MOVZX word +6; runs for real

UNIT_BLOCK = 0x40
TYPE_WORD = 0x0
COORD_POINTER = 0x2C
CO_BLOCK = 0x80
WORD_X = 0x2                       # the getter reads, unsigned
WORD_Y = 0x6
DWORD_X = 0xC                      # the type 2/4/5 direct reads
DWORD_Y = 0x10
PATTERN_OFF = 0x48                 # the real accessor's word
ROWS_BLOCK = 8 * ROW_SIZE

FAULT_DIRECT_EIP = 0x4C8138        # a null coordinate object on types 2/4/5
FAULT_PATTERN_EIP = 0x649189       # the real accessor through a null pointer

KEEP = 0xA5A5A5A5
CALL_LIMIT = 20000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
ENTRY_EBP = BASE - 0x18                        # after PUSH EBP with four stack words
TRY_POINT = ENTRY_EBP - 0x1C                   # the (x, y) pair the tries walk

UNIT_MEM = emu.HEAP + 0x10000
CO_MEM = emu.HEAP + 0x20000
TABLE_MEM = emu.HEAP + 0x30000
POINT_MEM = emu.HEAP + 0x40000
STATE_MEM = emu.HEAP + 0x50000          # the state block [0x744304] points at
CALC_PTR = 0x0CA1C41C
CELL_VAL = 0x0CA11E11
ROOM_VAL = 0x0CA11E22
SIZE_VAL = 5
SPOT_VAL = 0xF1D5DA7A
RANGE_ANSWER = 12

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes before it is applied to a fresh emulator.
MUTATIONS = [
    ("record_stride_240", 0x4C80EF, 0x3C, 0x40),             # skill * 0x23c becomes 0x240
    ("calc_word_reads_60", 0x4C8175, 0x64, 0x60),            # the calc pointer's offset
    ("distance_floor_zero", 0x4C819E, 0x01, 0x00),           # "under 2 taken as 1" floor
    ("pullback_by_sign_word", 0x4C81B6, 0xF9, 0xF7),         # IDIV's divisor ECX becomes EDX
    ("offset_a_bound_one", 0x4C81EB, 0x02, 0x01),            # a's high clamp bound
    ("first_miss_stays_put", 0x4C82CF, 0x75, 0x74),          # the counter==2 branch inverted
    ("open_check_inverted", 0x4C8295, 0x75, 0x74),           # the zero open answer fails
    ("los_check_inverted", 0x4C82AE, 0x74, 0x75),            # the nonzero los answer fails
    ("voice_row_12", 0x4C8317, 0x13, 0x12),                  # the impossible voice's row
]


def _u32(value):
    return value & MASK


def _s32(value):
    value &= MASK
    return value - (1 << 32) if value & SIGN else value


def idiv(dividend, divisor):
    """IDIV's quotient: truncated toward zero, the way game.exe divides."""
    quotient = abs(dividend) // abs(divisor)
    return -quotient if (dividend < 0) != (divisor < 0) else quotient


def clamp2(value):
    """The offset clamp in the disassembly: at most −2, at least 2."""
    if value <= -2:
        return -2
    return 2 if value >= 2 else value


def pick(items, index):
    """A scripted answer list: the entry at the index, the last one repeating."""
    return items[min(index, len(items) - 1)]


_READER = [None]          # the active machine's reader, set by build()


def _read_bytes(machine, address, count):
    data = machine.read(address, count)
    return int.from_bytes(data, "little")


class CaseFailure(Exception):
    """A run disagrees with the model."""


class Rig:
    """Hooks every replaced callee; the coordinate getters and the pattern
    accessor run for real over the planted fixtures. Each hook records its
    call, answers from the case's scripted lists and may move the point."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.cfg = None
        self.calls = {}
        machine.hook(RANGE_F, self._range, 4)
        machine.hook(DIST_F, self._dist, 3)
        machine.hook(CELL_F, self._cell, 1)
        machine.hook(IN_ROOM_F, self._in_room, 1)
        machine.hook(SIZE_F, self._size, 1)
        machine.hook(FIND_F, self._find, 5)
        machine.hook(OPEN_F, self._open, 5)
        machine.hook(LOS_F, self._los, 6)
        machine.hook(VOICE_F, self._voice, 0)
        if bytes(machine.read(FUNC, len(STOCK_HEAD))) != STOCK_HEAD:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK_HEAD)} "
                             f"head bytes the oracle reads")

    def take(self, name):
        index = self.calls.get(name, 0)
        self.calls[name] = index + 1
        return index

    def _range(self, machine):
        args = [_u32(machine.arg(index)) for index in range(4)]
        self.log.append(("range", *args))
        return self.cfg["range"] & MASK

    def _dist(self, machine):
        args = [_u32(machine.arg(index)) for index in range(3)]
        self.log.append(("dist", *args))
        return pick(self.cfg["distances"], self.take("dist")) & MASK

    def _cell(self, machine):
        self.log.append(("cell_of", _u32(machine.arg(0))))
        return CELL_VAL

    def _in_room(self, machine):
        ecx = _u32(machine.mu.reg_read(UC_X86_REG_ECX))
        edx = _u32(machine.mu.reg_read(UC_X86_REG_EDX))
        self.log.append(("in_room", ecx, edx, _u32(machine.arg(0))))
        return ROOM_VAL

    def _size(self, machine):
        self.log.append(("size_of", _u32(machine.arg(0))))
        return SIZE_VAL

    def _find(self, machine):
        args = [_u32(machine.arg(index)) for index in range(5)]
        point = _u32(machine.arg(1))
        before = (_u32(machine.r32(point)), _u32(machine.r32(point + 4)))
        self.log.append(("find", args[0], point, *before,
                         args[2], args[3], args[4]))
        answer = pick(self.cfg["spots"], self.take("find")) & MASK
        move = pick(self.cfg["spot_moves"], self.take("find_move"))
        if answer and move:
            machine.w32(point, (before[0] + move[0]) & MASK)
            machine.w32(point + 4, (before[1] + move[1]) & MASK)
        return answer

    def _open(self, machine):
        args = [_u32(machine.arg(index)) for index in range(5)]
        self.log.append(("open", *args))
        return pick(self.cfg["opens"], self.take("open")) & MASK

    def _los(self, machine):
        args = [_u32(machine.arg(index)) for index in range(6)]
        self.log.append(("los", *args))
        return pick(self.cfg["loss"], self.take("los")) & MASK

    def _voice(self, machine):
        ecx = _u32(machine.mu.reg_read(UC_X86_REG_ECX))
        edx = _u32(machine.mu.reg_read(UC_X86_REG_EDX))
        self.log.append(("voice", ecx, edx))
        return 0


def expected(cfg):
    """The event list, the final EAX and both point words: a transcription of
    the disassembly. A negative or past-the-end skill answers before any log;
    a null coordinate object on types 2/4/5 faults at the first direct read."""
    log = []
    points = {"x": _s32(cfg["x"]), "y": _s32(cfg["y"])}

    def finish(eax, move=None):
        final = dict(points)
        if move:
            final.update(move)
        return {"log": log, "eax": eax,
                "points": (final["x"] & MASK, final["y"] & MASK)}

    skill = _s32(cfg["skill"])
    if skill < 0 or skill >= cfg["row_count"]:
        return {"log": [], "eax": 0, "points": (cfg["x"] & MASK, cfg["y"] & MASK)}
    direct = cfg["unit_type"] in (2, 4, 5)
    if direct and cfg["co_null"]:
        return {"log": log, "fault": FAULT_DIRECT_EIP,
                "points": (cfg["x"] & MASK, cfg["y"] & MASK)}

    def coord(word_offset, dword_offset):
        """One of the unit's own coordinates through its type dispatch."""
        if cfg["co_null"]:
            return 0
        if direct:
            return _READER[0](CO_MEM + dword_offset, 4)
        return _READER[0](CO_MEM + word_offset, 2)

    x0, y0 = coord(WORD_X, DWORD_X), coord(WORD_Y, DWORD_Y)
    calc = _READER[0](TABLE_MEM + skill * ROW_SIZE + CALC_WORD, 4)
    log.append(("range", UNIT_MEM, calc, _u32(skill), cfg["level"] & MASK))
    range_answer = _s32(cfg["range"])

    def dist(px, py):
        log.append(("dist", UNIT_MEM, px & MASK, py & MASK))
        value = pick(cfg["distances"], rig_index("dist"))
        return _s32(value)

    rig_counter = {}

    def rig_index(name):
        index = rig_counter.get(name, 0)
        rig_counter[name] = index + 1
        return index

    distance = dist(points["x"], points["y"])
    if distance <= 1:
        distance = 1
    if distance > range_answer:
        points["x"] = (x0 + idiv(_s32((points["x"] - x0) * range_answer), distance)) & MASK
        points["y"] = (y0 + idiv(_s32((points["y"] - y0) * range_answer), distance)) & MASK
    offset_a = clamp2(_s32(points["y"] - y0))     # slot [EBP+0xc]: the y difference
    offset_b = clamp2(_s32(x0 - points["x"]))     # at [EBP-0xc]: unit minus x, clamped

    def miss(counter):
        """One missed try: the counter decrements once (0x4c82c6) and the next
        trial walks to that point, or (counter, None) ends the search."""
        counter -= 1
        if counter == 2:
            return counter, (points["x"] + offset_a, points["y"] + offset_b)
        if counter == 1:
            return counter, (points["x"] - offset_a, points["y"] - offset_b)
        if cfg["unit_type"] == 0:
            log.append(("voice", UNIT_MEM, 0x13))
        return counter, None

    point_x, point_y = points["x"], points["y"]
    counter = 3
    pattern = _READER[0](_READER[0](UNIT_MEM + COORD_POINTER, 4) + PATTERN_OFF, 4) \
        if not cfg["co_null"] else None
    while True:
        log.append(("cell_of", UNIT_MEM))
        log.append(("in_room", CELL_VAL, point_x & MASK, point_y & MASK))
        log.append(("size_of", UNIT_MEM))
        spot = pick(cfg["spots"], rig_index("find")) & MASK
        move = pick(cfg["spot_moves"], rig_index("find_move"))
        before_x, before_y = point_x & MASK, point_y & MASK
        log.append(("find", ROOM_VAL, TRY_POINT, before_x, before_y, SIZE_VAL, 0x1C09, 1))
        if spot and move:
            point_x = (before_x + move[0]) & MASK
            point_y = (before_y + move[1]) & MASK
        if not spot:
            counter, nxt = miss(counter)
            if nxt is None:
                return finish(0)
            point_x, point_y = nxt
            continue
        if cfg["co_null"]:       # the real accessor faults through a null pointer;
            return {"fault": FAULT_PATTERN_EIP, "log": log,   # the pullback already wrote back
                    "points": (points["x"] & MASK, points["y"] & MASK)}
        log.append(("open", spot, point_x & MASK, point_y & MASK, pattern, 0x1C09))
        opened = pick(cfg["opens"], rig_index("open")) & MASK
        if opened:
            counter, nxt = miss(counter)
            if nxt is None:
                return finish(0)
            point_x, point_y = nxt
            continue
        log.append(("los", x0 & MASK, y0 & MASK, point_x & MASK, point_y & MASK,
                    spot, 0x804))
        seen = pick(cfg["loss"], rig_index("los")) & MASK
        if not seen:
            counter, nxt = miss(counter)
            if nxt is None:
                return finish(0)
            point_x, point_y = nxt
            continue
        reached = dist(point_x, point_y)
        if reached <= range_answer:
            return finish(1, {"x": point_x & MASK, "y": point_y & MASK})
        counter, nxt = miss(counter)
        if nxt is None:
            return finish(0)
        point_x, point_y = nxt


def build(machine, over):
    """Plant every fixture and return the config the model replays from. The
    coordinate object carries four distinct values plus the pattern word; the
    skills table's only read word is the calc pointer at +0x64."""
    cfg = {"unit_type": 3, "skill": 4, "level": 7, "row_count": 8,
           "x": 0x21, "y": -0x17, "range": RANGE_ANSWER,
           "distances": [RANGE_ANSWER], "spots": [SPOT_VAL] * 3,
           "spot_moves": [None] * 3, "opens": [0] * 3, "loss": [1] * 3,
           "co_null": False}
    cfg.update(over)
    machine.mu.mem_write(UNIT_MEM, KEEP.to_bytes(4, "little") * (UNIT_BLOCK // 4))
    machine.w32(UNIT_MEM + TYPE_WORD, cfg["unit_type"])
    machine.w32(UNIT_MEM + COORD_POINTER, 0 if cfg["co_null"] else CO_MEM)
    machine.mu.mem_write(CO_MEM, KEEP.to_bytes(4, "little") * (CO_BLOCK // 4))
    for offset, value in ((WORD_X, 0x11), (WORD_Y, 0x22),
                          (DWORD_X, 0x330001), (DWORD_Y, 0x440002),
                          (PATTERN_OFF, 0x1C09)):
        machine.mu.mem_write(CO_MEM + offset, value.to_bytes(4, "little"))
    machine.mu.mem_write(TABLE_MEM, KEEP.to_bytes(4, "little") * ROWS_BLOCK)
    for index in range(cfg["row_count"]):
        machine.w32(TABLE_MEM + index * ROW_SIZE + CALC_WORD, CALC_PTR)
    machine.mu.mem_write(POINT_MEM, (_u32(cfg["x"]).to_bytes(4, "little")
                                     + (_u32(cfg["y"]) & MASK).to_bytes(4, "little")))
    machine.w32(G_STATE, STATE_MEM)
    machine.w32(STATE_MEM + TABLE_POINTER, TABLE_MEM)
    machine.w32(STATE_MEM + ROW_COUNT_WORD, cfg["row_count"])
    _READER[0] = lambda address, count: _read_bytes(machine, address, count)
    return cfg


def verify(machine, rig, cfg):
    """One real call against the model."""
    rig.log.clear()
    rig.cfg = cfg
    rig.calls.clear()
    unit_words_before = [machine.r32(UNIT_MEM + 4 * index)
                         for index in range(UNIT_BLOCK // 4)]
    co_before = machine.read(CO_MEM, CO_BLOCK)
    want = expected(cfg)
    fault = None
    eax = None
    try:
        eax = machine.call(FUNC, UNIT_MEM, cfg["level"] & MASK, POINT_MEM,
                           POINT_MEM + 4, regs={"eax": _u32(cfg["skill"])},
                           limit=CALL_LIMIT)
    except RuntimeError as err:
        fault = str(err)
        if "fault" not in want:
            raise CaseFailure(f"the run faulted ({fault}) but the model returns") from None
        if f"{want['fault']:08x}" not in fault:
            raise CaseFailure(f"the run faulted at the wrong place ({fault}), "
                              f"want eip {want['fault']:08x}") from None
    else:
        if "fault" in want:
            raise CaseFailure(f"the model faults at {want['fault']:08x} but the run returns")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"the run stopped at "
                              f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
        if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
            raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                              f"want {BASE:#x}")
        if _u32(eax) != want["eax"]:
            raise CaseFailure(f"eax: got {_u32(eax):#x} want {want['eax']:#x}")
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    points = (machine.r32(POINT_MEM), machine.r32(POINT_MEM + 4))
    if points != want["points"]:
        raise CaseFailure(f"the point: got ({points[0]:#x}, {points[1]:#x}) "
                          f"want ({want['points'][0]:#x}, {want['points'][1]:#x})")
    for index in range(UNIT_BLOCK // 4):
        if machine.r32(UNIT_MEM + 4 * index) != unit_words_before[index]:
            raise CaseFailure(f"the unit word {4 * index:#x} changed")
    if machine.read(CO_MEM, CO_BLOCK) != co_before:
        raise CaseFailure("the coordinate block changed")
    return cfg


class PeCheck:
    """The pristine bytes of game.exe, so a mutation's original is re-checked
    against the file and never against a machine another mutant touched."""

    def __init__(self, exe):
        pe = pefile.PE(str(exe), fast_load=True)
        self.base = pe.OPTIONAL_HEADER.ImageBase
        self.pe = pe

    def check(self, address, original):
        got = self.pe.get_data(address - self.base, 1)
        if bytes(got) != bytes([original]):
            raise SystemExit(f"game.exe has {got.hex()} at {address:08x}, want "
                             f"{original:08x} — the mutation table is stale")


# One case per gate and exit: the first-try hit, the pullback then a retry on
# the plus-offset point, a hit only on the minus-offset point, both no-hit
# endings with and without the voice, each of the three try gates failing on
# its own, direct coordinate types, the null coordinate object (including the
# faulting one), and a negative or past-the-end skill.
FIXED = [
    ("full_run", {}),
    ("pullback_then_hit", {"x": 400, "y": -300, "range": 10,
                           "distances": [99, 3], "spots": [0, SPOT_VAL]}),
    ("negative_range_pullback", {"range": -3, "distances": [0]}),
    ("minus_offset_hit", {"spots": [0, 0, SPOT_VAL]}),
    ("three_misses_player", {"unit_type": 0, "spots": [0] * 3}),
    ("three_misses_monster", {"unit_type": 1, "spots": [0] * 3}),
    ("open_blocks_every_try", {"opens": [1] * 3, "spots": [SPOT_VAL] * 3}),
    ("los_blocks_every_try", {"loss": [0] * 3}),
    ("range_check_fails", {"distances": [40], "spots": [SPOT_VAL] * 3}),
    ("spot_moved_then_hit", {"spot_moves": [(7, -3), None, None]}),
    ("direct_coord_unit", {"unit_type": 5}),
    ("unit_coord_null", {"co_null": True, "spots": [0] * 3}),
    ("direct_coord_faults", {"unit_type": 2, "co_null": True}),
    ("skill_negative", {"skill": -1}),
    ("skill_past_table", {"row_count": 4, "skill": 7}),
    ("offsets_clamped", {"x": -900, "y": 800, "unit_type": 0, "spots": [0] * 3}),
]


def random_case(rng):
    """Types on both sides of the dispatch and 0 for the voice, scripted lists
    with repeated tails, points around the unit and past it, and every gate
    able to fail on any try."""
    return {
        "unit_type": rng.choice([3, 2, 4, 5, 0, 1, 6]),
        "skill": rng.randrange(0, 8),
        "level": rng.choice([rng.getrandbits(32), 0, 1]),
        "row_count": rng.choice([4, 8, 16]),
        "x": rng.choice([rng.randrange(-400, 401), 0, 1, -1]),
        "y": rng.choice([rng.randrange(-400, 401), 0, 1, -1]),
        "range": rng.choice([rng.randrange(0, 40), 0, 1]),
        "distances": [rng.choice([rng.randrange(0, 60), 0, 1, 2]) for _ in range(5)],
        "spots": [rng.choice([SPOT_VAL, SPOT_VAL, 0]) for _ in range(4)],
        "spot_moves": [rng.choice([None, None, (rng.randrange(-3, 4), rng.randrange(-3, 4))])
                       for _ in range(5)],
        "opens": [rng.choice([0, 0, 1]) for _ in range(4)],
        "loss": [rng.choice([1, 1, 0]) for _ in range(4)],
        "co_null": rng.random() < 0.15,
    }


def probe(exe, address, broken, over):
    """One fresh emulator bent at a mutation's byte, run one case against the
    stock model. Its emulators die on return, so only ever two are alive."""
    mutant = emu.Emu(str(exe))
    mrig = Rig(mutant)
    mutant.mu.mem_write(address, bytes([broken]))
    cfg = build(mutant, over)
    try:
        verify(mutant, mrig, cfg)
        return False
    except CaseFailure:
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261228)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    pe_check = PeCheck(exe)
    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    for name, over in FIXED:
        cfg = build(machine, over)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
    made = len(FIXED)
    rng = random.Random(args.seed)
    while made < args.count:
        cfg = build(machine, random_case(rng))
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed (seed {args.seed}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} skill_target_point_search")

    if args.mutation_check:
        for name, address, original, broken in MUTATIONS:
            pe_check.check(address, original)      # the table matches game.exe
            caught = False
            for entry in FIXED:                    # fixed cases first, so --count 1
                if probe(exe, address, broken, entry[1]):   # reaches it
                    caught = True
                    break
            if not caught:       # no fixed case sees it; random probes must
                index = len(FIXED)
                while not caught and index < len(FIXED) + 60:
                    if probe(exe, address, broken,
                             random_case(random.Random(args.seed + 9000 + index))):
                        caught = True
                    index += 1
            if not caught:
                raise SystemExit(f"mutant {name} at {address:08x} survived every case")
            print(f"caught FUN_{FUNC:08x}.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()