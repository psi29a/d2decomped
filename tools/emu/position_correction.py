# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004804e0 on game.exe 1.14d, against a model written from its disassembly.

    cd tools/emu
    .venv/bin/python position_correction.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004804e0

The client's position correction (net-packets.md "Position correction"). A
packet or a command reports where a unit is: `FUN_004804e0(unit, x, y, a, b, c)`
takes the unit in ECX, the reported x in EDX and four stack dwords, and `RET
0x10`. The x and y are words; `a` picks the tolerance and `b`/`c` are the
second candidate point.

Three things happen before any decision. A zero x or a zero y returns at once,
and so does a nonzero answer from `FUN_00464820(unit)` (collision.md:609, the
town / selectable split). Otherwise the report is stored on the unit — the x at
+0x8c and the y at +0x8e, one dword between them — and the unit's room comes
from `FUN_00620bb0` with the unit pushed as its argument.

The tolerance is in subtiles and depends on who the unit is:

| case | tolerance |
|---|---|
| `a` == 1 | 10 |
| `a` == 2 | 0 |
| the client's own player | (ping + 50) >> 7, plus 3 walking, 7 running, else 5 |
| a monster (`unit+0` == 1) with `unit+0x10` in 3..11 | 5 for 3..5, else 7 |
| anything else | 15 |

Outside it the correction runs. Within it the unit is where the report says,
unless the `b`/`c` pair is nearer: `FUN_006492a0` is `(x2-x1)^2 + (y2-y1)^2`,
the reported point counts as far when its square is 100 or more, or when
`b`/`c` is no nearer. A unit inside the tolerance whose gap flagged it, or
whose square is far, snaps its screen point — the isometric basis
`FUN_00643260`, `(x-y)*16` and `(x+y)*8` — through `FUN_004dbf20` and stops
there unless the flag survived.

The correction looks the point up twice: `FUN_00463740(room, x, y)` for the
unit's room, then `FUN_00619da0(DAT_007a0634, x, y)` for the act when the room
holds nothing. With neither, the report is dropped. With one, the client's own
player is never moved: the client sends C→S 0x5f carrying the position it
thinks it has (`FUN_0045ae20` then `FUN_0045adf0`, `FUN_004785d0`). Anything
else is snapped (`FUN_00463180`) when `unit+0` is 0 and re-pathed
(`FUN_00650c60`) otherwise.

## The oracle

The oracle drives game.exe's own code against a unit block in the emulated heap
and hooks the thirteen calls whose bodies the trace does not cover.
`FUN_006492a0` and `FUN_00643260` run for real: both are self-contained
arithmetic, so a case that misreads them fails on the calls that follow. The
model recomputes the tolerance, the two gaps, the square distances, the screen
basis and the tail, and predicts the event list, the dword at unit +0x8c, the
unit's three fields, EAX and the ESP a `RET 0x10` leaves. EAX is the last
answer the function saw, which on the early returns is the caller's, and which
`FUN_00643260` leaves as the reported x.

Cases cover both zero guards, the town answer, each tolerance row, the moving
table's two arms and its out-of-range fall-through, the gaps on either side of
the tolerance, the square-distance threshold of 100 in both directions, the
same-point gate, both `FUN_004dbf20` answers, a room cell and an act cell, and
each of the three tails. `--mutation-check` plants one defect at a time in the
model, and `CLAIMS` lists them.

`d2d` writes the packet's point into the unit without a tolerance
(not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EAX, \
    UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4804E0
NAME = "client_position_correction"

TOWN_CHECK = 0x464820           # collision.md:609, the town / selectable split
ROOM_GET = 0x620BB0             # unit_roomtype, names.tsv
PATH_X_GET = 0x45ADF0           # the path's subtile x, collision.md:1158
PATH_Y_GET = 0x45AE20           # the path's subtile y, collision.md:1164
PLAYERNO = 0x463DD0             # client_playerno, the client's own player
PING_GET = 0x44CE60             # the client's ping, net-packets.md
SCREEN_X_GET = 0x620650         # the path's screen x, automap.md:91
SCREEN_Y_GET = 0x6206B0         # the path's screen y, automap.md:91
AT_POINT = 0x4DBF20             # the top unit at a screen point
CELL_IN_ROOM = 0x463740         # FUN_00463740(room, x, y), collision.md:2029
CELL_GLOBAL = 0x619DA0          # FUN_00619da0(DAT_007a0634, x, y), the act search
SEND_SHORT = 0x4785D0           # NET_D2GS_CLIENT_Send_SHORT_SHORT, collision.md:721
SNAP_PLAYER = 0x463180          # another player snaps, net-packets.md:112
REPATH = 0x650C60               # a monster re-paths, net-packets.md:113

UNIT_TYPE = 0x0                 # the first dword, collision.md:1177
UNIT_MODE = 0x10
UNIT_PATH = 0x2C
UNIT_REPORT = 0x8C              # the x word at +0x8c, the y word at +0x8e
LEVEL_GLOBAL = 0x7A0634         # the client act, collision.md:2034
SEND_CODE = 0x5F                # C→S 0x5f, net-packets.md

MOVING_INDEX = (0, 0, 0, 1, 1, 1, 1, 1, 1)     # the bytes at 0x480768
TARGET_PRESET = 0x0BADBEEF      # what prepare leaves at +0x8c before the store
CALL_LIMIT = 200_000
ESP_AFTER_RET = emu.STACK + emu.STACK_SIZE - 0x1000


def _u32(value):
    return value & 0xFFFFFFFF


def _s32(value):
    value = _u32(value)
    return value - 0x100000000 if value >= 0x80000000 else value


def _reg(e, name):
    register = {"ECX": UC_X86_REG_ECX, "EDX": UC_X86_REG_EDX}.get(name, UC_X86_REG_EAX)
    return _u32(e.mu.reg_read(register))


def _gap(a, b):
    """|a - b| the way 0x4805fa..0x480602 leaves it: a signed 32-bit magnitude."""
    d = _s32(_u32(a) - _u32(b))
    return _s32(-d if d < 0 else d)


def _square(dx, dy):
    """FUN_006492a0: dx*dx + dy*dy in 32 bits, the two IMULs wrapping."""
    return _u32(_u32(dx) ** 2 + _u32(dy) ** 2)


def _screen(x, y):
    """FUN_00643260: the subtile pair into the isometric basis, both halves wrap."""
    return _u32((x - y) << 4), _u32(_u32(x + y) * 8)


class CaseFailure(Exception):
    """One case that does not match the model."""


def build(seed, **overrides):
    """One case: the reported point, the unit's three fields and the answers of
    the thirteen hooked calls."""
    rng = random.Random(seed)
    words = tuple(range(0, 0x140)) + (0xFFF0, 0xFFFF)
    cfg = {"x": rng.choice(words), "y": rng.choice(words),
           "a1": rng.choice((0, 0, 0, 1, 2, 3, 0xFFFFFFFF)),
           "a2": rng.choice((-8, 0, 1, 2, 40, 0xFFFFFFFF)),
           "a3": rng.choice(words + (0x80000000,)),
           "type": rng.choice((0, 0, 1, 1, 2, 0xFFFFFFFF)),
           "mode": rng.choice(tuple(range(0, 14)) + (2, 3, 11, 12, 0x80000000)),
           "path": rng.getrandbits(32) & ~0xF,
           "is_own": rng.choice((True, True, False)),
           "town": rng.choice((0, 0, 0, 1, 0x80000000)),
           "room": rng.getrandbits(32) & ~0xF,
           "path_x": rng.choice(tuple(range(0, 0x140)) + (0xFFFF, 0x80000000)),
           "path_y": rng.choice(tuple(range(0, 0x140)) + (0xFFFF, 0x80000000)),
           "ping": rng.choice((0, 1, 50, 78, 79, 0x400000, 0xFFFFFFFF,
                               rng.getrandbits(32))),
           "screen_x": rng.getrandbits(32), "screen_y": rng.getrandbits(32),
           "at_point": (rng.choice((0, 0, 1)), rng.choice((0, 0, 1))),
           "cell_room": rng.choice((0, 0, 1, 0x80000000)),
           "cell_global": rng.choice((0, 0, 1, 0x80000000)),
           "level": rng.getrandbits(32) & ~0xF,
           "send_answer": rng.getrandbits(32), "snap_answer": rng.getrandbits(32),
           "repath_answer": rng.getrandbits(32), "eax": rng.getrandbits(32)}
    cfg.update(overrides)
    return cfg


class Rig:
    """One emulator for many runs; the unit block and the thirteen hooked calls
    are the oracle's, the function with `FUN_006492a0` and `FUN_00643260` is
    game.exe's."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.cfg = None
        self.unit = machine.alloc(0x200)
        self.at_seen = 0
        machine.hook(TOWN_CHECK, self.town, 0)
        machine.hook(ROOM_GET, self.room, 1)
        machine.hook(PATH_X_GET, self.path_x, 0)
        machine.hook(PATH_Y_GET, self.path_y, 0)
        machine.hook(PLAYERNO, self.playerno, 0)
        machine.hook(PING_GET, self.ping, 0)
        machine.hook(SCREEN_X_GET, self.screen_x, 0)
        machine.hook(SCREEN_Y_GET, self.screen_y, 0)
        machine.hook(AT_POINT, self.at_point, 1)
        machine.hook(CELL_IN_ROOM, self.cell_in_room, 1)
        machine.hook(CELL_GLOBAL, self.cell_global, 3)
        machine.hook(SEND_SHORT, self.send_short, 1)
        machine.hook(SNAP_PLAYER, self.snap_player, 2)
        machine.hook(REPATH, self.repath, 5)

    def town(self, e):
        self.events.append(("town", _reg(e, "ECX")))
        return self.cfg["town"]

    def room(self, e):
        self.events.append(("room", _reg(e, "ECX"), _u32(e.arg(0))))
        return self.cfg["room"]

    def path_x(self, e):
        """0x45adf0 reads unit+0 and returns the path's subtile x. It leaves ECX
        as the unit for type 2 and above 3, and as the path for the rest
        (0x45ae01); the tail's `MOV CL,0x5f` reads that register."""
        self.events.append(("path_x",))
        unit = _reg(e, "ECX")
        kind = _s32(e.r32(unit))
        e.mu.reg_write(UC_X86_REG_ECX, unit if kind == 2 or kind > 3
                       else _u32(self.cfg["path"]))
        return self.cfg["path_x"]

    def path_y(self, _e):
        self.events.append(("path_y",))
        return self.cfg["path_y"]

    def playerno(self, _e):
        self.events.append(("player",))
        return self.cfg["player"]

    def ping(self, _e):
        self.events.append(("ping",))
        return self.cfg["ping"]

    def screen_x(self, _e):
        self.events.append(("screen_x",))
        return self.cfg["screen_x"]

    def screen_y(self, _e):
        self.events.append(("screen_y",))
        return self.cfg["screen_y"]

    def at_point(self, e):
        answer = self.cfg["at_point"][min(self.at_seen, 1)]
        self.at_seen += 1
        self.events.append(("at_point", _reg(e, "ECX"), _reg(e, "EDX"), _u32(e.arg(0))))
        return answer

    def cell_in_room(self, e):
        self.events.append(("cell_room", _reg(e, "ECX"), _reg(e, "EDX"), _u32(e.arg(0))))
        return self.cfg["cell_room"]

    def cell_global(self, e):
        self.events.append(("cell_global", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
        return self.cfg["cell_global"]

    def send_short(self, e):
        self.events.append(("send5f", _reg(e, "ECX"), _reg(e, "EDX"), _u32(e.arg(0))))
        return self.cfg["send_answer"]

    def snap_player(self, e):
        self.events.append(("snap", _reg(e, "ECX"), _reg(e, "EDX"),
                            _u32(e.arg(0)), _u32(e.arg(1))))
        return self.cfg["snap_answer"]

    def repath(self, e):
        self.events.append(("repath", _u32(e.arg(0)), _u32(e.arg(1)),
                            _u32(e.arg(2)), _u32(e.arg(3)), _u32(e.arg(4))))
        return self.cfg["repath_answer"]

    def prepare(self, cfg):
        self.cfg = cfg
        self.events = []
        self.at_seen = 0
        m = self.machine
        cfg["unit"] = self.unit
        cfg["player"] = self.unit if cfg["is_own"] else _u32(self.unit + 0x400)
        m.w32(self.unit + UNIT_TYPE, _u32(cfg["type"]))
        m.w32(self.unit + UNIT_MODE, _u32(cfg["mode"]))
        m.w32(self.unit + UNIT_PATH, _u32(cfg["path"]))
        m.w32(self.unit + UNIT_REPORT, TARGET_PRESET)
        m.w32(LEVEL_GLOBAL, _u32(cfg["level"]))

    def run(self, cfg):
        self.prepare(cfg)
        self.machine.call(FUNC, cfg["y"], cfg["a1"], cfg["a2"], cfg["a3"],
                          ecx=cfg["unit"], edx=cfg["x"], limit=CALL_LIMIT,
                          regs={"eax": cfg["eax"]})
        m = self.machine
        return {"events": list(self.events),
                "eax": _u32(m.mu.reg_read(UC_X86_REG_EAX)),
                "esp": _u32(m.mu.reg_read(UC_X86_REG_ESP)),
                "eip": _u32(m.mu.reg_read(UC_X86_REG_EIP)),
                "report": _u32(m.r32(self.unit + UNIT_REPORT)),
                "fields": tuple(_u32(m.r32(self.unit + off))
                                for off in (UNIT_TYPE, UNIT_MODE, UNIT_PATH))}


def tolerance(cfg, claim):
    """The tolerance in subtiles, and the events it costs."""
    events = []
    kind, mode = cfg["type"], cfg["mode"]
    if cfg["a1"] == 1:
        value = 15 if claim == "tolerance_one_is_fifteen" else 10
    elif cfg["a1"] == 2:
        value = 5 if claim == "tolerance_two_is_five" else 0
    elif cfg["unit"] == cfg["player"]:
        events.append(("player",))
        events.append(("ping",))
        if mode == 1:
            base = 5 if claim == "walking_base_is_five" else 3
        elif mode == 3:
            base = 5 if claim == "running_base_is_five" else 7
        else:
            base = 5
        if claim == "ping_offset_is_zero":
            value = base + (_u32(cfg["ping"]) >> 7)
        elif claim == "ping_shift_is_eight":
            value = base + ((_u32(cfg["ping"] + 0x32)) >> 8)
        elif claim == "ping_shift_is_arithmetic":
            value = base + (_s32(cfg["ping"] + 0x32) >> 7)
        else:
            value = base + ((_u32(cfg["ping"] + 0x32)) >> 7)
    else:
        events.append(("player",))
        value = 10 if claim == "others_base_is_ten" else 15
        moving = kind == (0 if claim == "moving_is_type_zero" else 1)
        if moving:
            slot = _u32(mode - 3)
            if slot <= (5 if claim == "moving_range_is_five" else 8):
                pick = MOVING_INDEX[slot]
                if claim == "moving_table_is_seven":
                    pick = 1
                elif claim == "moving_table_is_five":
                    pick = 0
                elif claim == "moving_table_shifted":
                    pick = MOVING_INDEX[(slot + 1) % 9]
                value = 5 if pick == 0 else 7
    if claim == "tolerance_is_one_more":
        value += 1
    return value, events


def model(cfg, claim=None):
    """What the function should do, from the disassembly and the case only."""
    events = []
    unit = cfg["unit"]
    x, y = cfg["x"] & 0xFFFF, cfg["y"] & 0xFFFF
    state = {"eax": cfg["eax"], "far": 0, "stored": False}

    def done(answer):
        if not state["stored"]:
            report = TARGET_PRESET
        elif claim == "report_x_not_stored":
            report = TARGET_PRESET | (y << 16)
        elif claim == "report_y_not_stored":
            report = TARGET_PRESET | x
        else:
            report = _u32((y << 16) | x)
        return {"events": list(events), "eax": _u32(answer), "report": _u32(report),
                "esp": ESP_AFTER_RET, "eip": emu.RET_MAGIC,
                "fields": (_u32(cfg["type"]), _u32(cfg["mode"]), _u32(cfg["path"]))}

    def tail():
        """0x4806da: the room's cell, then the act's, then the three tails."""
        events.append(("cell_room", _u32(cfg["room"]), x, y))
        cell = state["eax"] = _u32(cfg["cell_room"])
        if cell == 0:
            events.append(("cell_global", _u32(cfg["level"]), x, y))
            cell = state["eax"] = _u32(cfg["cell_global"])
            if cell == 0:
                return done(0)
        events.append(("player",))
        if unit == cfg["player"]:
            events.append(("path_y",))
            events.append(("path_x",))
            kind = _s32(cfg["type"])
            keeps = _u32(cfg["unit"]) if kind == 2 or kind > 3 else _u32(cfg["path"])
            events.append(("send5f", (_u32(keeps) & 0xFFFFFF00) | SEND_CODE,
                           _u32(cfg["path_x"]), _u32(cfg["path_y"])))
            return done(cfg["send_answer"])
        if _u32(cfg["type"]) != 0:
            events.append(("repath", _u32(cfg["path"]), unit, cell, x, y))
            return done(cfg["repath_answer"])
        events.append(("snap", unit, cell, x, y))
        return done(cfg["snap_answer"])

    def near():
        """0x480678: the unit is inside the tolerance, so ask what is there."""
        events.append(("screen_x",))
        events.append(("screen_y",))
        sx, sy = _screen(x, y)
        if claim == "screen_basis_is_swapped":
            sx, sy = _screen(y, x)
        elif claim == "screen_basis_scale_is_wrong":
            sx, sy = _u32((x - y) << 4), _u32(_u32(x + y) * 16)
        elif claim == "screen_basis_is_skipped":
            sx, sy = x, y
        state["eax"] = x                       # FUN_00643260 leaves the x it read
        if not (x == _u32(cfg["path_x"]) or y == _u32(cfg["path_y"])
                or claim == "same_point_gate_is_dropped"):
            events.append(("at_point", unit, _u32(cfg["screen_x"]), _u32(cfg["screen_y"])))
            answer = state["eax"] = _u32(cfg["at_point"][0])
            keep_going = answer == 0
            if claim == "first_at_point_is_inverted":
                keep_going = not keep_going
            if keep_going:
                events.append(("at_point", unit, sx, sy))
                answer = state["eax"] = _u32(cfg["at_point"][1])
                run_it = answer == 0
                if claim == "second_at_point_is_inverted":
                    run_it = not run_it
                if run_it:
                    return tail()
        if claim == "gate_at_6cb_is_inverted" or state["far"] != 0:
            return tail()
        return done(state["eax"])

    # 0x4804ec: the two zero guards, then the town / selectable split.
    if (x == 0) != (claim == "zero_x_is_ignored"):
        return done(cfg["eax"])
    if (y == 0) != (claim == "zero_y_is_ignored"):
        return done(cfg["eax"])
    events.append(("town", unit))
    if _u32(cfg["town"]) != 0 and claim != "town_answer_is_ignored":
        return done(cfg["town"])

    # 0x480514: the report lands on the unit, then the room and the path.
    state["stored"] = True
    events.append(("room", unit, unit))
    events.append(("path_x",))
    events.append(("path_y",))
    tol, extra = tolerance(cfg, claim)
    events.extend(extra)

    # 0x4805f5: the two gaps against the tolerance.
    if claim == "x_gap_without_magnitude":
        over = _s32(x - _u32(cfg["path_x"])) > tol
    elif claim == "x_gap_is_ge":
        over = _gap(x, _u32(cfg["path_x"])) >= tol
    else:
        over = _gap(x, _u32(cfg["path_x"])) > tol
    if over and claim != "far_flag_is_never_set":
        state["far"] = 1
    if claim != "y_gap_is_never_checked":
        if claim == "y_gap_without_magnitude":
            gap = _s32(y - _u32(cfg["path_y"]))
        elif claim == "y_gap_is_ge":
            gap = _gap(y, _u32(cfg["path_y"])) + 1
        else:
            gap = _gap(y, _u32(cfg["path_y"]))
        if not (gap > tol or state["far"] != 0):
            return near()

    # 0x48062a: the second candidate point.
    if _u32(cfg["a1"]) != 0 and claim != "a_gate_is_inverted":
        return tail()
    if _s32(cfg["a2"]) <= (-1 if claim == "b_gate_is_strict" else 0):
        return tail()
    square = _square(x - _u32(cfg["path_x"]), y - _u32(cfg["path_y"]))
    if claim == "square_is_unsigned":
        far_square = square >= 100
    else:
        far_square = _s32(square) >= (101 if claim == "square_threshold_is_101" else 100)
    if far_square:
        return tail()
    other = _square(_u32(cfg["a2"]) - _u32(cfg["path_x"]),
                    _u32(cfg["a3"]) - _u32(cfg["path_y"]))
    closer = _s32(square) >= _s32(other) if claim == "square_order_is_swapped" \
        else _s32(other) >= _s32(square)
    if closer:
        return tail()
    if claim != "far_is_left_set":
        state["far"] = 0
    return near()


def verify(rig, cfg, machine, claim=None):
    """Run one case and compare the run with the model, field by field."""
    got = rig.run(cfg)
    want = model(cfg, claim)
    for key in ("events", "report", "fields", "eax", "esp", "eip"):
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
    if key == "fields":
        for name, g, w in zip(("type", "mode", "path"), got, want, strict=True):
            if g != w:
                return f"unit {name}: got=0x{g:08x} want=0x{w:08x}"
    return (f"{key}: got=0x{got:08x} want=0x{want:08x}" if isinstance(got, int)
            else f"{key}: got={got!r} want={want!r}")


OWN = dict(is_own=True, type=0, mode=5, town=0)
MONSTER = dict(is_own=False, type=1, mode=4, town=0)
STATIC = dict(is_own=False, type=2, mode=0, town=0)

FIXED = (
    ("own_player_run", dict(OWN, x=0x40, y=0x40, path_x=0x40, path_y=0x40,
                            ping=78, a1=0, a2=0)),
    ("own_player_walk", dict(OWN, mode=1, x=0x40, y=0x40, path_x=0x44, path_y=0x3C,
                             ping=200, a1=3, a2=8)),
    ("own_player_huge_ping", dict(OWN, ping=0x400000, x=0x40, y=0x40, path_x=0x40,
                                  path_y=0x40, a1=0, a2=8)),
    ("own_player_walk_edge", dict(OWN, mode=1, x=0x44, y=0x40, path_x=0x40,
                                  path_y=0x40, ping=200, a1=0, a2=8)),
    ("own_player_walk_over", dict(OWN, mode=1, x=0x45, y=0x40, path_x=0x40,
                                  path_y=0x40, ping=200, a1=0, a2=8)),
    ("own_player_run_over", dict(OWN, mode=3, x=0x47, y=0x40, path_x=0x40,
                                 path_y=0x40, ping=200, a1=0, a2=8)),
    ("own_player_ping_edge", dict(OWN, mode=5, x=0x46, y=0x40, path_x=0x40,
                                  path_y=0x40, ping=78, a1=0, a2=8)),
    ("own_player_shift_edge", dict(OWN, mode=5, x=0x47, y=0x40, path_x=0x40,
                                   path_y=0x40, ping=206, a1=0, a2=8)),
    ("own_player_high_ping", dict(OWN, mode=5, x=0x40, y=0x40, path_x=0x40,
                                  path_y=0x40, ping=0x80000000, a1=0, a2=8)),
    ("own_player_far", dict(OWN, x=0x90, y=0x90, path_x=0x10, path_y=0x10,
                            ping=0, a1=0, a2=0)),
    ("own_player_reports", dict(OWN, x=0x80, y=0x80, path_x=0x10, path_y=0x10,
                                ping=0, cell_room=1, a1=0, a2=0)),
    ("own_player_no_cell", dict(OWN, x=0x80, y=0x80, path_x=0x10, path_y=0x10,
                                ping=0, cell_room=0, cell_global=0, a1=0, a2=0)),
    ("own_player_act_cell", dict(OWN, x=0x80, y=0x80, path_x=0x10, path_y=0x10,
                                 ping=0, cell_room=0, cell_global=1, a1=0, a2=0)),
    ("monster_still", dict(MONSTER, x=0x20, y=0x20, path_x=0x20, path_y=0x20,
                           a1=0, a2=0)),
    ("monster_moving_near", dict(MONSTER, mode=4, x=0x21, y=0x20, path_x=0x20,
                                 path_y=0x20, a1=0, a2=0)),
    ("monster_moving_far", dict(MONSTER, mode=8, x=0x30, y=0x20, path_x=0x20,
                                path_y=0x20, a1=0, a2=0)),
    ("monster_mode_out_of_range", dict(MONSTER, mode=12, x=0x30, y=0x20,
                                       path_x=0x20, path_y=0x20, a1=0, a2=0)),
    ("monster_mode_two", dict(MONSTER, mode=2, x=0x20, y=0x20, path_x=0x20,
                              path_y=0x20, a1=0, a2=0)),
    ("monster_moving_edge", dict(MONSTER, mode=4, x=0x26, y=0x20, path_x=0x20,
                                 path_y=0x20, a1=0, a2=8)),
    ("monster_moving_high", dict(MONSTER, mode=10, x=0x2A, y=0x20, path_x=0x20,
                                 path_y=0x20, a1=0, a2=8)),
    ("monster_table_top", dict(MONSTER, mode=11, x=0x26, y=0x20, path_x=0x20,
                               path_y=0x20, a1=0, a2=8)),
    ("type_zero_moving", dict(MONSTER, type=0, mode=4, x=0x2A, y=0x20,
                              path_x=0x20, path_y=0x20, a1=0, a2=8)),
    ("monster_repaths", dict(MONSTER, x=0x80, y=0x80, path_x=0x10, path_y=0x10,
                             a1=0, a2=0)),
    ("player_snaps", dict(MONSTER, type=0, x=0x80, y=0x80, path_x=0x10,
                          path_y=0x10, a1=0, a2=0)),
    ("static_other", dict(STATIC, x=0x50, y=0x50, path_x=0x50, path_y=0x50,
                          a1=0, a2=0)),
    ("static_other_over", dict(STATIC, x=0x5C, y=0x50, path_x=0x50, path_y=0x50,
                               a1=0, a2=8)),
    ("tolerance_one", dict(STATIC, x=0x5C, y=0x50, path_x=0x50, path_y=0x50,
                           a1=1, a2=0)),
    ("tolerance_one_within", dict(STATIC, x=0x55, y=0x50, path_x=0x50, path_y=0x50,
                                  a1=1, a2=0)),
    ("tolerance_two", dict(STATIC, x=0x50, y=0x50, path_x=0x50, path_y=0x50,
                           a1=2, a2=0)),
    ("tolerance_two_closer", dict(STATIC, x=0x55, y=0x50, path_x=0x50, path_y=0x50,
                                  a1=2, a2=0x51, a3=0x50)),
    ("second_point_closer", dict(STATIC, x=0x51, y=0x50, path_x=0x50, path_y=0x50,
                                 a1=2, a2=0x50, a3=0x50)),
    ("second_point_further", dict(STATIC, x=0x51, y=0x50, path_x=0x50, path_y=0x50,
                                  a1=2, a2=0x200, a3=0x200)),
    ("b_gate_zero", dict(OWN, mode=1, ping=0, x=4, y=1, path_x=0, path_y=0,
                         a1=0, a2=0, a3=1)),
    ("square_huge_x_gap", dict(STATIC, x=0xFFFF, y=0x40, path_x=0, path_y=0x40,
                               a1=0, a2=0x8000, a3=0x8040)),
    ("square_at_threshold", dict(OWN, mode=1, ping=0, x=0x4A, y=0x40,
                                 path_x=0x40, path_y=0x40, a1=0, a2=0x41,
                                 a3=0x40)),
    ("square_closer_own", dict(OWN, mode=5, ping=0, x=0x46, y=0x40, path_x=0x40,
                               path_y=0x40, a1=0, a2=0x41, a3=0x40)),
    ("first_at_point_hit", dict(STATIC, x=0x51, y=0x51, path_x=0x50, path_y=0x50,
                                a1=2, a2=0x51, a3=0x50, at_point=(1, 0))),
    ("both_at_point_miss", dict(STATIC, x=0x51, y=0x51, path_x=0x50, path_y=0x50,
                                a1=2, a2=0x51, a3=0x50, at_point=(0, 0))),
    ("zero_x", dict(STATIC, x=0, y=0x20, path_x=0x20, path_y=0x20, a1=0, a2=0)),
    ("zero_y", dict(STATIC, x=0x20, y=0, path_x=0x20, path_y=0x20, a1=0, a2=0)),
    ("town_answer", dict(STATIC, town=1, x=0x20, y=0x20, path_x=0x20, path_y=0x20,
                         a1=0, a2=0)),
    ("y_gap_negative", dict(STATIC, x=0x10, y=0x10, path_x=0x10,
                            path_y=0x7FFFFFFF, a1=0, a2=8)),
    ("negative_path", dict(STATIC, x=0x10, y=0x10, path_x=0xFFFFFFF0,
                           path_y=0x7FFFFFFF, a1=0, a2=0)),
    ("wrapped_report", dict(STATIC, x=0xFFFF, y=0xFFF0, path_x=0, path_y=0,
                            a1=0, a2=0)),
)


CLAIMS = (
    "zero_x_is_ignored", "zero_y_is_ignored", "town_answer_is_ignored",
    "report_x_not_stored", "report_y_not_stored", "tolerance_one_is_fifteen",
    "tolerance_two_is_five", "walking_base_is_five", "running_base_is_five",
    "others_base_is_ten", "ping_offset_is_zero", "ping_shift_is_eight",
    "ping_shift_is_arithmetic", "moving_is_type_zero", "moving_range_is_five",
    "moving_table_is_seven", "moving_table_is_five", "moving_table_shifted",
    "tolerance_is_one_more", "x_gap_without_magnitude", "y_gap_without_magnitude",
    "x_gap_is_ge", "y_gap_is_ge", "y_gap_is_never_checked",
    "far_flag_is_never_set",
    "gate_at_6cb_is_inverted", "far_is_left_set", "a_gate_is_inverted",
    "b_gate_is_strict", "square_threshold_is_101", "square_is_unsigned",
    "square_order_is_swapped", "screen_basis_is_swapped",
    "screen_basis_scale_is_wrong", "screen_basis_is_skipped",
    "same_point_gate_is_dropped", "first_at_point_is_inverted",
    "second_at_point_is_inverted",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=64)
    parser.add_argument("--seed", type=int, default=20261215)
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

    made = 0
    for name, overrides in FIXED:
        cfg = build(args.seed + made, **overrides)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(args.seed + made)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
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
        print("mutants ok")


if __name__ == "__main__":
    main()