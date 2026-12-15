# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004ae210 (monster_light_apply) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python monster_light_apply.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ae210

1. FUN_004ae210 (0x4ae210..0x4ae315) takes a unit in ECX and gives it a light.
   Four guards come first: the unit is not null, its type word `+0` is 1 (a
   monster), its class id `+4` is signed in `[0, [+0xa80])` and its MonStats
   row (`[+0xa78] + id * 0x1a8`) is not null. DAT_00744304 is the tables
   header (compcode.md, datatbls.md).
2. The MonStats2 row comes from `FUN_00451fe0` (the class id again: the
   MonStats row's `+0x18` word indexes the 0x134-stride table at `[+0xa90]`);
   a null row stops the function. Its byte `+0x11e` is the monster's own light
   radius and `+0x11f..+0x121` are the light's three colour bytes.
3. The radius starts as the larger of that byte and the gear light
   (`FUN_0063ebd0`, whose AL is compared): `CMP AL,CL` with `JNC` keeps AL when
   it is not below CL, and CL otherwise. The unit's room (`FUN_00620bb0`) gives its level id
   (`FUN_0061a1b0`).
4. In the Den of Evil (level id 8, level_ids.hpp `kDenOfEvil`) the quest
   state byte `FUN_004b92e0(0, 1)` (byte 1 of S->C 0x5e's 37 at 0x7c0ea4,
   cursor-units.md) opens a special case: while unit flag 0x200000 is clear
   (`FUN_00451f30`) and the MonStats row's `+0x4c` byte is neither 1 nor 2,
   the radius becomes 3 whatever the gear gave.
5. The light is built by `FUN_00474160(unit, mode 0, radius, 0xff, r, g, b)`;
   the old light at `+0x64` is freed first (`FUN_00464930`) when it is set,
   the new pointer is stored there and `FUN_00464cf0` sets the radius at
   `+0x68`. A radius of 0 on the ordinary path stops before any of that.
6. Callers pass the unit in ECX: `FUN_004ae8d0` (0x4aeb82), `FUN_004aff60`
   (0x4affaf), `FUN_00478bb0` (0x478c75) and `FUN_004aedd0` (0x4af058).

## The oracle

The MonStats table is real memory the body walks itself: each case writes the
tables header pointer, a four-row table at `[+0xa78]` with its count at
`[+0xa80]`, and the `+0x4c` byte of the row. Eight collaborators are hooked
with the rule the disassembly and the existing rows give: the MonStats2 row,
the gear light, `unit_room`, `room_level_id`, the quest state byte, the unit
flag test, the light builder (recording its mode, radius, alpha and three
colour bytes) and the free / radius pair.

Each case checks the ordered call trace and the light pointer left at `+0x64`
against a Python model. The fixed cases cover a non-monster unit, a null
unit, a class id out of range and a negative one, a null MonStats2 row, the
MonStats2 radius above and below the gear light, a gear answer whose high bytes
differ from its AL, radius 0 (no light at all), the Den case with the quest
byte down and up, the flag set, each excluded `+0x4c` value, a Den radius
that ignores a zero gear light, and an old light that has to be freed.
Sixteen planted bugs are checked: the type test dropped, the Den level test
dropped, the quest byte ignored, the flag test inverted, `+0x4c` values 1 and
2 allowed, the Den radius 4, the MonStats2 radius dropped and the pair inverted,
the gear answer taken whole, the zero radius building a light, the colour bytes read one byte
late, the alpha dropped, the old light kept, the radius store dropped and the
light mode 1. Each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4AE210
NAME = "monster_light_apply"

TABLES = 0x744304            # PTR_DAT_00744304: the data tables header
MONSTATS_BASE = 0xA78        # the MonStats rows, 0x1a8 a row
MONSTATS_COUNT = 0xA80
MS2_ROW = 0x451FE0           # the class id (ECX) -> the MonStats2 row, or 0
GEAR_LIGHT = 0x63EBD0        # stack unit -> the gear light (only AL counts)
UNIT_ROOM = 0x620BB0         # names.tsv unit_room
ROOM_LEVEL = 0x61A1B0        # names.tsv room_level_id
QUEST_BYTE = 0x4B92E0        # two stack arguments -> a state byte
FLAG_ANY = 0x451F30          # names.tsv unit_flags_c4_any: ECX unit, EDX mask
LIGHT_NEW = 0x474160         # (ECX unit, EDX mode, five stack arguments) -> the light
LIGHTMAP_FREE = 0x464930     # names.tsv unit_free_lightmap
RADIUS_SET = 0x464CF0        # names.tsv unit_set_light_radius

MONSTER = 1
DEN = 8                      # level_ids.hpp kDenOfEvil
DEN_RADIUS = 3
CLIENT_FLAG = 0x200000       # unit +0xc4: the client's own units (units.md)
CAP_BYTE = 0x11E             # the MonStats2 light radius
COLOUR = (0x11F, 0x120, 0x121)
ROWS = 4                     # the MonStats rows the case builds
ROW_STRIDE = 0x1A8
ROW_FLAG = 0x4C              # the MonStats byte that excludes 1 and 2
LIGHT_SLOT = 0x64
CALL_LIMIT = 20000
POISON = 0xA5A5A5A5
OLD_LIGHT = 0x31313131
ROOM_ADDRESS = 0x52525252
NEW_LIGHT = 0x41414141


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """One emulator for many runs: the hooks are registered once and read the
    per-case state each run sets before calling."""

    def __init__(self, machine):
        self.machine = machine
        self.state = {}
        self.trace = []

    def install(self):
        m = self.machine
        s = self.state
        t = self.trace

        def ms2_row(e):
            t.append(("ms2", _u32(e.mu.reg_read(UC_X86_REG_ECX))))
            return s["ms2"]

        def gear(e):
            t.append(("gear", _u32(s["gear"])))    # the answer the body compares AL of
            return s["gear"]

        def room(e):
            t.append(("room", _u32(e.arg(0))))
            return s["room"]

        def level(e):
            t.append(("level", _u32(e.arg(0))))
            return s["level"]

        def quest(e):
            t.append(("quest", _u32(e.arg(1)), _u32(e.arg(0))))
            return s["quest"]

        def flag_any(e):
            t.append(("flag", _u32(e.mu.reg_read(UC_X86_REG_EDX))))
            return s["client"]

        def light_new(e):
            t.append(("light_new", _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                      _u32(e.mu.reg_read(UC_X86_REG_EDX)), e.arg(0),
                      e.arg(1), e.arg(2), e.arg(3), e.arg(4)))
            return s["light"]

        def free(e):
            t.append(("free",))
            return 0

        def radius_set(e):
            t.append(("radius_set", _u32(e.mu.reg_read(UC_X86_REG_EDX))))
            return 0

        m.hook(MS2_ROW, ms2_row, 0)
        m.hook(GEAR_LIGHT, gear, 1)
        m.hook(UNIT_ROOM, room, 1)
        m.hook(ROOM_LEVEL, level, 1)
        m.hook(QUEST_BYTE, quest, 2)
        m.hook(FLAG_ANY, flag_any, 0)
        m.hook(LIGHT_NEW, light_new, 5)
        m.hook(LIGHTMAP_FREE, free, 0)
        m.hook(RADIUS_SET, radius_set, 0)


def build(machine, seed, **overrides):
    """A monster, its MonStats table and the hooked answers."""
    rng = random.Random(seed)
    cfg = dict(
        kind=rng.choice((MONSTER, MONSTER, MONSTER, 0, 2, 4)),
        null_unit=False,
        cls=rng.choice((0, 1, 2, ROWS - 1, ROWS, ROWS + 3, -1, -9)),
        row_flag=rng.choice((0, 0, 1, 2, 3, 200)),
        has_ms2=rng.choice((True, True, False)),
        gear=rng.randrange(256),
        cap=rng.choice((0, 1, 3, 8, 255)),
        level=rng.choice((DEN, DEN, DEN, 1, 9, 40, 109)),
        quest=rng.choice((0, 1)),
        client=rng.choice((0, 1)),
        red=rng.randrange(256),
        green=rng.randrange(256),
        blue=rng.randrange(256),
        old_light=rng.choice((0, OLD_LIGHT)),
    )
    cfg.update(overrides)

    header = _u32(machine.alloc(0xB00))
    rows = _u32(machine.alloc(ROWS * ROW_STRIDE))
    for i in range(ROWS):
        machine.mu.mem_write(rows + i * ROW_STRIDE + ROW_FLAG, bytes([cfg["row_flag"] & 0xFF]))
    tables = machine.view("data_tables", header)
    tables.monstats = rows
    tables.spawn_class_count = ROWS
    machine.w32(TABLES, header)

    ms2 = _u32(machine.alloc(0x140))
    machine.mu.mem_write(ms2 + CAP_BYTE, bytes([cfg["cap"] & 0xFF]))
    for offset, value in zip(COLOUR, (cfg["red"], cfg["green"], cfg["blue"]), strict=True):
        machine.mu.mem_write(ms2 + offset, bytes([value & 0xFF]))

    if cfg["null_unit"]:
        unit = 0
    else:
        unit = _u32(machine.alloc(0x100))
        unit_view = machine.view("unit", unit)
        unit_view.type = cfg["kind"]
        unit_view["class"] = cfg["cls"]
        machine.w32(unit + LIGHT_SLOT, cfg["old_light"])

    cfg["unit"] = unit
    cfg["ms2"] = ms2 if cfg["has_ms2"] else 0
    return cfg


def model(cfg, claim=None):
    """The trace and the light slot the run should end with, from the
    disassembly; a claim plants one wrong rule the real code has to break."""
    trace = []
    unit = cfg["unit"]
    kept = cfg["old_light"]                     # the slot keeps what build put there
    if unit == 0:
        return trace, kept

    kind = cfg["kind"]
    if claim != "type_test_dropped" and kind != MONSTER:
        return trace, kept

    cls = cfg["cls"]
    if cls < 0 or cls >= ROWS:
        return trace, kept

    trace.append(("ms2", _u32(cls)))
    ms2 = cfg["ms2"]
    if ms2 == 0:
        return trace, kept

    gear = _u32(cfg["gear"]) & 0xFF                # the body compares AL only
    if claim == "gear_low_byte_only":
        gear = _u32(cfg["gear"])                   # the whole answer
    trace.append(("gear", _u32(cfg["gear"])))

    cap = cfg["cap"]
    trace.append(("room", _u32(unit)))
    trace.append(("level", ROOM_ADDRESS))

    den = cfg["level"] == DEN
    if claim == "den_level_dropped":
        den = True
    if claim == "cap_max_dropped":
        radius = gear
    elif claim == "cap_max_inverted":
        radius = min(gear, cap)
    else:
        radius = max(gear, cap)
    radius &= 0xFF

    special = False
    if den:
        trace.append(("quest", 1, 0))
        if cfg["quest"] or claim == "quest_byte_ignored":
            raised = not cfg["client"] if claim != "client_flag_inverted" else cfg["client"]
            trace.append(("flag", CLIENT_FLAG))
            if raised:
                excluded = (1, 2) if claim not in ("row_flag_one_allowed", "row_flag_two_allowed") else \
                    ((2,) if claim == "row_flag_one_allowed" else (1,))
                if cfg["row_flag"] not in excluded:
                    special = True

    if special:
        radius = DEN_RADIUS if claim != "den_radius_four" else 4
    else:
        if radius == 0:
            if claim != "zero_radius_builds":
                return trace, kept
            radius = 1                        # the planted model builds one anyway

    trace.append(("light_new", _u32(unit), 1 if claim == "light_mode_one" else 0, radius,
                  0 if claim == "light_alpha_dropped" else 0xFF,
                  cfg["red"], cfg["green"], cfg["blue"]))
    if claim == "colour_byte_late":
        trace[-1] = ("light_new", trace[-1][1], trace[-1][2], radius, trace[-1][4],
                     cfg["green"], cfg["blue"], 0)

    if cfg["old_light"] and claim != "old_light_kept":
        trace.append(("free",))
    trace.append(("radius_set", radius))
    slot = kept if claim == "radius_store_dropped" else NEW_LIGHT
    return trace, slot


def verify(machine, rig, cfg, claim=None):
    rig.state.update(
        ms2=cfg["ms2"], gear=cfg["gear"], room=ROOM_ADDRESS, level=cfg["level"],
        quest=cfg["quest"], client=cfg["client"], light=NEW_LIGHT,
    )
    del rig.trace[:]
    machine.call(FUNC, ecx=cfg["unit"], limit=CALL_LIMIT)

    want = model(cfg, claim)
    problems = []
    if rig.trace != want[0]:
        problems.append(f"trace {rig.trace!r} != {want[0]!r}")
    if cfg["unit"]:
        slot = _u32(machine.r32(cfg["unit"] + LIGHT_SLOT))
        if slot != want[1]:
            problems.append(f"+0x64 {slot:#x} != {want[1]:#x}")
    if problems:
        raise CaseFailure(f"{cfg!r}: " + "; ".join(problems))


FIXED = (
    ("monster_plain", dict(kind=MONSTER, cls=1, cap=9, gear=4, level=1, has_ms2=True,
                           old_light=OLD_LIGHT)),
    ("monster_capped", dict(kind=MONSTER, cls=0, cap=3, gear=200, level=1, has_ms2=True,
                         old_light=0)),
    ("monster_gear_wide", dict(kind=MONSTER, cls=2, cap=9, gear=0x105, level=9,
                            has_ms2=True)),
    ("monster_radius_zero", dict(kind=MONSTER, cls=1, cap=0, gear=0, level=1, has_ms2=True,
                               old_light=OLD_LIGHT)),
    ("monster_ms2_null", dict(kind=MONSTER, cls=1, has_ms2=False, cap=9, gear=4, level=DEN)),
    ("monster_not_monster", dict(kind=2, cls=1, cap=9, gear=4, level=DEN, old_light=OLD_LIGHT)),
    ("monster_class_high", dict(kind=MONSTER, cls=ROWS + 1, cap=9, gear=4, level=1)),
    ("monster_class_negative", dict(kind=MONSTER, cls=-3, cap=9, gear=4, level=1)),
    ("monster_null", dict(null_unit=True, kind=MONSTER, cls=1, level=DEN)),
    ("den_quest_down", dict(kind=MONSTER, cls=1, level=DEN, quest=0, client=0, row_flag=0,
                            has_ms2=True, gear=7, cap=20)),
    ("den_quest_up", dict(kind=MONSTER, has_ms2=True, cls=1, level=DEN, quest=1, client=0, row_flag=0,
                          gear=7, cap=20, red=1, green=2, blue=3)),
    ("den_client_flag", dict(kind=MONSTER, has_ms2=True, cls=1, level=DEN, quest=1, client=1, row_flag=0,
                             gear=7, cap=20)),
    ("den_row_flag_one", dict(kind=MONSTER, has_ms2=True, cls=1, level=DEN, quest=1, client=0, row_flag=1,
                              gear=7, cap=20)),
    ("den_row_flag_two", dict(kind=MONSTER, has_ms2=True, cls=1, level=DEN, quest=1, client=0, row_flag=2,
                              gear=7, cap=20)),
    ("den_over_zero_gear", dict(kind=MONSTER, cls=3, level=DEN, quest=1, client=0,
                                row_flag=0, has_ms2=True, gear=0, cap=0)),
    ("den_other_level", dict(kind=MONSTER, has_ms2=True, cls=1, level=9, quest=1, client=0, row_flag=0,
                             gear=7, cap=20)),
)

CLAIMS = (
    "type_test_dropped",
    "den_level_dropped",
    "quest_byte_ignored",
    "client_flag_inverted",
    "row_flag_one_allowed",
    "row_flag_two_allowed",
    "den_radius_four",
    "cap_max_dropped",
    "cap_max_inverted",
    "gear_low_byte_only",
    "zero_radius_builds",
    "colour_byte_late",
    "light_alpha_dropped",
    "old_light_kept",
    "radius_store_dropped",
    "light_mode_one",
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

    made = 0
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, **overrides)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(machine, args.seed + 900000 + index, **overrides)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()
