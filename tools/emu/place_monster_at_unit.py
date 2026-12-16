# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b2f70 (place_monster_at_unit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python place_monster_at_unit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005b2f70

FUN_005b2f70 (`0x5b2f70..0x5b303c`, 208 bytes, `ret 0x14`) fills the 40-byte
placement block the monster placement `FUN_005b2a00` reads, then calls it and
returns its answer. ECX is the game, EDX an optional record and the five stack
words are the unit to copy a spot from, the MonStats class, a count, a radius
and a request word. The block, laid out as `FUN_005b2a00` reads it
(`[EDI+0x4]` the room, `[EDI+0x8]` the record, `[EDI+0xc]` the class,
`[EDI+0x24]` the request word):

| offset | value |
|---|---|
| +0x00 | ECX, the game |
| +0x04 | `FUN_00620bb0(unit)`, the unit's room |
| +0x08 | EDX, the record (null picks a spot in the room) |
| +0x0c | stack word 2, the MonStats class |
| +0x10 | stack word 3 |
| +0x14 | 0 |
| +0x18 | the unit's spot x |
| +0x1c | the unit's spot y |
| +0x20 | stack word 4, the radius |
| +0x24 | the low word of stack word 5 |

The spot comes from the unit's path. A type at `[unit]` of 2, 4 or 5 reads the
static path: x at `path+0xc` and y at `path+0x10`, with no null check on the
path. Any other type takes `path_get_x` / `path_get_y` (`FUN_006488c0`,
`FUN_00648900`) on `path+0x2c`, and a null path gives 0 for both without
calling them. The answer of `FUN_005b2a00` comes back unchanged.

Four callers place a pack this way (`FUN_0054df80` the evil hut leader,
`FUN_0054e090` the imp and minion group, `FUN_0054e1e0` a champion's company
at radius 4, `FUN_005a0c00` a unique's minions with the request word 0x40),
each pushing the same five words with the unit last (monsters.md "Room
population", "Champions and uniques").

## The oracle

The room getter and the two spot getters are hooked and answer from a script;
`FUN_005b2a00` is hooked and records the 40 bytes it is handed, so the block
is the claim. The fixed list pins each source: one case per type that reads
the static path (2, 4, 5), one per type that calls the getters (0, 1, 3, 6, 7),
a null path on a dynamic type, a null record and a request word of 0x40.
Random cases vary the type, the path, the record and the words; the model
computes the log and the block before the call and compares after it.

`--mutation-check` flips one expectation per defect, checked against the fixed
list first so `--count 1` reaches it.

d2d spawns its own units through another path (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5B2F70
ROOM_GETTER = 0x620BB0     # unit_roomtype: the unit's room; hooked
SPOT_X = 0x6488C0          # path_get_x; hooked
SPOT_Y = 0x648900          # path_get_y; hooked
PLACE = 0x5B2A00           # the monster placement; hooked, records the block
STATIC_TYPES = (2, 4, 5)   # [unit] values whose spot comes from the static path words
STATIC_X = 0xC             # path + 0xc: the static x
STATIC_Y = 0x10            # path + 0x10: the static y
PATH_FIELD = 0x2C          # unit + 0x2c: the path
BLOCK_SIZE = 0x28          # the placement block, 10 dwords
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _word(v):
    return v & 0xFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.room = 0                   # what ROOM_GETTER answers
        self.spot_x = 0                 # what SPOT_X answers
        self.spot_y = 0                 # what SPOT_Y answers
        self.answer = 0                 # what PLACE answers
        self.log = []                   # (kind, argument) in call order

    def install(self):
        m = self.machine

        def room(e):
            self.log.append(("room", _u32(e.arg(0))))
            return _u32(self.room)

        def spot_x(e):
            self.log.append(("getx", _u32(e.arg(0))))
            return _u32(self.spot_x)

        def spot_y(e):
            self.log.append(("gety", _u32(e.arg(0))))
            return _u32(self.spot_y)

        def place(e):
            block = e.read(_u32(e.mu.reg_read(UC_X86_REG_ECX)), BLOCK_SIZE)
            words = tuple(int.from_bytes(block[i:i + 4], "little")
                          for i in range(0, BLOCK_SIZE - 2, 4))
            self.log.append(("place", words))
            return _u32(self.answer)

        m.hook(ROOM_GETTER, room, 1)
        m.hook(SPOT_X, spot_x, 1)
        m.hook(SPOT_Y, spot_y, 1)
        m.hook(PLACE, place, 0)


def build(machine, seed, **overrides):
    """A unit with a path, a game, an optional record and the five stack words."""
    rng = random.Random(seed)
    unit_type = rng.choice((0, 1, 2, 3, 4, 5, 6, 7))
    cfg = {"unit_type": unit_type, "has_path": rng.random() < 0.75,
           "has_record": rng.random() < 0.85,
           "class_id": rng.choice((0x1C5, 0x1EC, 0x211, 0x13)),
           "count": rng.choice((0, 1, 3)), "radius": rng.choice((3, 4, 0x40)),
           "request": rng.choice((0, 1, 0x40)),
           "static_x": rng.choice((0x14, 0x28)), "static_y": rng.choice((0x28, 0x64)),
           "spot_x": rng.choice((0x1E, 0x32)), "spot_y": rng.choice((0x3C, 0x0A))}
    cfg.update(overrides)
    if cfg["unit_type"] in STATIC_TYPES:
        cfg["has_path"] = True          # the static branch reads the path without a null check

    unit = _u32(machine.alloc(0x100))
    path = _u32(machine.alloc(0x40)) if cfg["has_path"] else 0
    record = _u32(machine.alloc(0x40)) if cfg["has_record"] else 0
    unit_view = machine.view("unit", unit)
    unit_view.type = _u32(cfg["unit_type"])
    unit_view.path = path
    if path:
        machine.w32(path + STATIC_X, _u32(cfg["static_x"]))
        machine.w32(path + STATIC_Y, _u32(cfg["static_y"]))

    return dict(cfg, unit=unit, path=path, record=record,
                game=_u32(machine.alloc(0x40)), room=_u32(machine.alloc(0x20)),
                answer=_u32(machine.alloc(4)))


def expected(cfg, claim):
    """The call log and the answer the run must produce, with one defect planted."""
    log = []
    unit = _u32(cfg["unit"])
    path = _u32(cfg["path"])
    game = _u32(cfg["game"])
    record = _u32(cfg["record"])
    unit_type = _u32(cfg["unit_type"])

    def spot(gate, null_call, offset_wrong, getter_dropped, unit_arg,
             static_value, dynamic_value):
        """One spot word: which source runs, what it gives and what it is called with."""
        static = unit_type in STATIC_TYPES
        if gate == "dropped":
            static = False
        elif gate == "inverted":
            static = not static
        elif gate == "type_two_dynamic" and unit_type == 2:
            static = False
        elif gate == "type_four_dynamic" and unit_type == 4:
            static = False
        elif gate == "type_three_static" and unit_type == 3:
            static = True
        if static:
            return (dynamic_value if offset_wrong else static_value), None
        if not path and not null_call:
            return 0, None                      # a null path gives 0 without a call
        if getter_dropped:
            return 0, None
        return dynamic_value, unit if unit_arg else path

    gate_x = ("dropped" if claim == "x_static_gate_dropped" else
              "inverted" if claim == "x_static_gate_inverted" else
              "type_two_dynamic" if claim == "x_type_two_dynamic" else
              "type_four_dynamic" if claim == "x_type_four_dynamic" else None)
    gate_y = ("dropped" if claim == "y_static_gate_dropped" else
              "inverted" if claim == "y_static_gate_inverted" else
              "type_three_static" if claim == "y_type_three_static" else None)

    room_entry = ("room", game if claim == "room_lookup_arg_is_game" else unit)
    if claim != "room_lookup_after_spot":
        log.append(room_entry)                  # bug: the room is read once the spot is known

    x_value, x_called = spot(gate_x, claim == "x_null_path_getter",
                             claim == "x_static_offset_wrong",
                             claim == "x_dynamic_getter_dropped",
                             claim == "x_getter_unit_arg",
                             _u32(cfg["static_x"]), _u32(cfg["spot_x"]))
    if x_called is not None:
        log.append(("getx", x_called))

    y_value, y_called = spot(gate_y, claim == "y_null_path_getter",
                             claim == "y_static_offset_wrong",
                             claim == "y_dynamic_getter_dropped",
                             claim == "y_getter_unit_arg",
                             _u32(cfg["static_y"]), _u32(cfg["spot_y"]))
    if y_called is not None:
        log.append(("gety", y_called))

    if claim == "room_lookup_after_spot":
        log.append(room_entry)

    x, y = x_value, y_value
    if claim == "spot_fields_swapped":
        x, y = y, x                             # bug: the two spot words swap
    radius, request = _u32(cfg["radius"]), _word(cfg["request"])
    if claim == "radius_and_flags_swapped":
        radius, request = request, radius       # bug: the radius and the request swap
    radius_word = 0 if claim == "radius_field_zero" else radius
    flags_word = radius if claim == "radius_field_zero" else request
    if claim == "flags_word_zero":
        flags_word = 0

    block = [
        0 if claim == "game_field_zero" else game,
        0 if claim == "room_field_zero" else
        _u32(cfg["record"]) if claim == "room_field_is_record" else _u32(cfg["room"]),
        0 if claim == "record_field_zero" else record,
        0 if claim == "class_field_zero" else
        _u32(cfg["count"]) if claim == "class_field_is_third_arg" else _u32(cfg["class_id"]),
        0 if claim == "third_field_zero" else _u32(cfg["count"]),
        1 if claim == "zero_field_one" else 0,
        x, y, radius_word, flags_word,
    ]
    if claim == "room_lookup_dropped":
        block[1] = 0
    log.append(("place", tuple(block)))
    answer = 0 if claim == "answer_zeroed" else _u32(cfg["answer"])
    return log, answer


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    rig.room = _u32(cfg["room"])
    rig.spot_x = _u32(cfg["spot_x"])
    rig.spot_y = _u32(cfg["spot_y"])
    rig.answer = _u32(cfg["answer"])

    got = machine.call(FUNC, _u32(cfg["unit"]), _u32(cfg["class_id"]), _u32(cfg["count"]),
                       _u32(cfg["radius"]), _u32(cfg["request"]),
                       ecx=_u32(cfg["game"]), edx=_u32(cfg["record"]), limit=CALL_LIMIT)

    want_log, want_answer = expected(cfg, claim)

    def require(label, got_value, want_value):
        if got_value != want_value:
            raise CaseFailure(f"{label}: got {got_value} want {want_value}")

    require("call log", rig.log, want_log)      # the block travels in the last log entry
    require("answer", _u32(got), want_answer)


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one source
FIXED = (
    ("type_zero_dynamic", {"unit_type": 0, "has_path": True}),
    ("type_one_dynamic", {"unit_type": 1, "has_path": True}),
    ("type_two_static", {"unit_type": 2}),
    ("type_four_static", {"unit_type": 4}),
    ("type_five_static", {"unit_type": 5}),
    ("type_three_dynamic", {"unit_type": 3, "has_path": True}),
    ("null_path_dynamic", {"unit_type": 1, "has_path": False}),
    ("type_six_dynamic", {"unit_type": 6, "has_path": True}),
    ("type_seven_dynamic", {"unit_type": 7, "has_path": True}),
    ("null_path_type_six", {"unit_type": 6, "has_path": False}),
    ("no_record", {"has_record": False, "unit_type": 0}),
    ("request_word", {"unit_type": 0, "request": 0x40, "radius": 3}),
    ("zero_radius", {"unit_type": 2, "radius": 0}),
    ("one_count", {"unit_type": 3, "count": 1}),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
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
    rig.install()

    fixed = []
    for index, (name, over) in enumerate(FIXED):
        cfg = build(machine, 9_001_207 + index * 101, **over)
        fixed.append((name, cfg))

    made = 0
    for _name, cfg in fixed:
        run_case(machine, rig, cfg, None)
        made += 1
    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005b2f70 place_monster_at_unit")

    if args.mutation_check:
        claims = ("game_field_zero", "room_field_zero", "room_field_is_record",
                  "room_lookup_dropped", "room_lookup_arg_is_game", "room_lookup_after_spot",
                  "record_field_zero", "class_field_zero", "class_field_is_third_arg",
                  "third_field_zero", "zero_field_one", "spot_fields_swapped",
                  "radius_field_zero", "flags_word_zero", "radius_and_flags_swapped",
                  "x_static_gate_dropped", "x_static_gate_inverted", "y_static_gate_dropped",
                  "y_static_gate_inverted", "x_static_offset_wrong", "y_static_offset_wrong",
                  "x_dynamic_getter_dropped", "y_dynamic_getter_dropped", "x_null_path_getter",
                  "y_null_path_getter", "x_getter_unit_arg", "y_getter_unit_arg",
                  "x_type_two_dynamic", "x_type_four_dynamic", "y_type_three_static",
                  "answer_zeroed")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(fixed):
                    cfg = dict(fixed[probe][1])
                else:
                    cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005b2f70.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()