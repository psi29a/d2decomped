# SPDX-License-Identifier: GPL-3.0-or-later
"""Who Whirlwind's pass finds in stock game.exe 1.14d: whole subtiles within 5 of the whirler's, not 5 cells.

    export D2_MPQ_DIR=/path/to/data                                   # its bin/game.exe
    cd tools/emu && .venv/bin/python whirlwind_reach.py gen 20000 1 > cases.txt   # `wx wy ux uy`
    .venv/bin/python whirlwind_reach.py game cases.txt > game.txt           # each case and `| found`
    ../../build/tests/test_whirlwind_reach --cases cases.txt | grep ' | ' > d2d.txt
    .venv/bin/python whirlwind_reach.py compare game.txt d2d.txt           # `N cases, M differ`; exit 1 on a difference
    .venv/bin/python whirlwind_reach.py inc 1500 1 > ../../tests/whirlwind_reach_cases.inc
    .venv/bin/python whirlwind_reach.py --mutation-check                   # the model against game.exe, then 5 mutants caught

Whirlwind's do 76 (FUN_005d9580), on a pass its hit timer allows, asks FUN_0056bd10 for the unit to strike
(0x5d969f): ECX and EDX as the do has them (EDX the whirler), x 0, y 0, radius 5 (`push 5` at 0x5d9695),
flags 3, the last unit's id (FUN_00644500) and no count out. FUN_0056bd10 ors the flags with 0xa783 and walks
the units round the whirler with FUN_0056b7e0 (x and y 0: the centre is the whirler's own subtile,
FUN_0045adf0 / FUN_0045ae20; check_no_aura 0) and its callback 0x56bcd0, which keeps the lowest id above the
last one, else the lowest at or below it; FUN_0056bd10 answers that unit, or 0 when the walk took none.
A case: the whirler (a player) and one other unit, their 16.16 path coordinates (path +0 x, +4 y: subtiles in
the high word). The answer: 1 when FUN_0056bd10 answers the unit. The last id is -1, as on a whirl's first
pass; with one unit about the pick is that unit either way.
Run for real: FUN_0056bd10, its callback 0x56bcd0, the walk FUN_0056b7e0, the centre's getters FUN_0045adf0 /
FUN_0045ae20, the unit's FUN_006488c0 / FUN_00648900 (the path's high words) and the distance FUN_006492a0
(dx^2 + dy^2 against radius^2, 0x56b957).
Hooked (inputs, not the claim): the whirler's room FUN_00620bb0 and its near list FUN_00619790 (one room
holding the unit), the town-room test FUN_0061ab00 (0: flag 0x2000 skips a town's rooms; not this claim), the
room's reach FUN_0056b770 (1: walk_room_reach.py runs it), the aurafilter's unit test
FUN_0056b3e0 (1: which units the 0xa783 filter refuses is not this claim) and the noAura flag FUN_00457490 (0).
`--mutation-check` also runs every case with the unit as a player (type 0): the walk reads a player's path as a
monster's (0x56b8f1..0x56b934), and the answers must not change.
So Whirlwind finds a unit when its whole subtile is within 5 subtiles of the whirler's whole subtile; the place
inside a subtile plays no part.
"""
import random
import sys

import emu

USAGE = "usage: whirlwind_reach.py gen N SEED | game CASES | compare GAME D2D | inc N SEED | --mutation-check"
PICK, RADIUS = 0x56BD10, 5
SUBTILE = (100, 3000)                    # case bounds: a coordinate's subtile
WHIRLER_FRACTION = (0x100, 0xFF00)       # the whirler's place in its subtile
SPAN = 30                                # the unit up to this many subtiles from the whirler (d2d's old reach was 25)
UNIT_ID = 500
MAX_SEQ = 1_000_000
MUTATIONS = (                            # (patches, what they do)
    (((0x56B957, b"\x7e"),), "the walk refuses a unit on the radius itself (jle for jl)"),
    (((0x6488E9, b"\x0f\xb7\x40\x00"),), "the unit's x read from its fraction word"),
    (((0x648929, b"\x0f\xb7\x40\x02"),), "the unit's y read as its x"),
    (((0x56BCE2, b"\x73"),), "the ring takes an id below the last one as the next (jae for jbe)"),
    (((0x56BD6F, b"\xeb"),), "the pick answers only the next above, never the wrap"),
)


class Rig:
    """A whirler, one unit in one room, and the pass's pick, patched if asked."""

    def __init__(self, patches=()):
        """Load game.exe, apply the patches, build the units and hook the callees."""
        self.e = e = emu.Emu()
        for at, data in patches:
            e.mu.mem_write(at, data)
            e.mu.ctl_remove_cache(at, at + len(data))
        if not patches and (e.read(0x56B954, 5) != b"\x39\x45\xec\x7c\x3e" or e.read(0x56B809, 6) != b"\x83\x7d\x10\x00\x0f\x8e"
                            or e.read(0x5D9690, 9) != b"\x6a\x00\x50\x6a\x03\x6a\x05\x6a\x00"
                            or e.read(0x5D969F, 5) != b"\xe8\x6c\x26\xf9\xff"):
            raise SystemExit("whirlwind_reach: FUN_0056b7e0's tests or do 76's call aren't where expected in this game.exe")
        self.game = e.alloc(0x100)
        self.whirler, self.unit = e.alloc(0x100), e.alloc(0x100)
        self.whirler_path, self.unit_path = e.alloc(0x100), e.alloc(0x100)
        self.room, self.rooms = e.alloc(0x100), e.alloc(4)
        whirler = e.view("unit", self.whirler)
        unit = e.view("unit", self.unit)
        whirler.type = 0                          # unit type: a player
        whirler.id = 1
        unit.id = UNIT_ID
        whirler.path = self.whirler_path
        unit.path = self.unit_path
        e.view("room", self.room).units = self.unit   # the room's first unit; its +0xe8 (next) stays 0
        e.w32(self.rooms, self.room)

        def room_list(engine):
            """FUN_00619790(room, &list, &count): the one room."""
            engine.w32(engine.arg(1), self.rooms)
            engine.w32(engine.arg(2), 1)
            return 0

        e.hook(0x620BB0, lambda engine: self.room, 1)
        e.hook(0x619790, room_list, 3)
        e.hook(0x61AB00, lambda engine: 0, 1)
        e.hook(0x56B770, lambda engine: 1, 0)
        e.hook(0x56B3E0, lambda engine: 1, 1)
        e.hook(0x457490, lambda engine: 0, 0)

    def run(self, case, unit_type=1):
        """1 when the pass's pick answers the unit, 0 when it answers none."""
        e = self.e
        whirler_x, whirler_y, unit_x, unit_y = case
        e.view("unit", self.unit).type = unit_type
        for path, x, y in ((self.whirler_path, whirler_x, whirler_y), (self.unit_path, unit_x, unit_y)):
            view = e.view("path", path)
            view.x = x >> 16
            view.x_fraction = x & 0xFFFF
            view.y = y >> 16
            view.y_fraction = y & 0xFFFF
        picked = e.call(PICK, 0, 0, RADIUS, 3, 0xFFFFFFFF, 0, ecx=self.game, edx=self.whirler, require_return=True)
        if picked not in (0, self.unit):
            raise RuntimeError(f"pick answered {picked:#x}")
        return int(picked == self.unit)


def model(case):
    """The rule d2d ports (rules::area_reach on the path subtiles, radius 5)."""
    whirler_x, whirler_y, unit_x, unit_y = case
    dx, dy = (unit_x >> 16) - (whirler_x >> 16), (unit_y >> 16) - (whirler_y >> 16)
    return int(dx * dx + dy * dy <= RADIUS * RADIUS)


def gen(count, seed):
    """`count` cases, half the units near the 5-subtile rim, the rest out to SPAN: (wx, wy, ux, uy)."""
    rng = random.Random(seed)
    for _ in range(count):
        centre_x = rng.randint(SUBTILE[0] + SPAN, SUBTILE[1] - SPAN)
        centre_y = rng.randint(SUBTILE[0] + SPAN, SUBTILE[1] - SPAN)
        span = RADIUS + 2 if rng.random() < 0.5 else SPAN
        unit_x = centre_x + rng.randint(-span, span)
        unit_y = centre_y + rng.randint(-span, span)
        yield ((centre_x << 16) | rng.randint(*WHIRLER_FRACTION), (centre_y << 16) | rng.randint(*WHIRLER_FRACTION),
               (unit_x << 16) | rng.randrange(1 << 16), (unit_y << 16) | rng.randrange(1 << 16))


def parse(line):
    """A case line's four numbers, bounded; None for anything else."""
    words = line.split()
    if len(words) != 4 or not all(word.isdecimal() for word in words):
        return None
    case = tuple(map(int, words))
    whirler_ok = all(WHIRLER_FRACTION[0] <= value & 0xFFFF <= WHIRLER_FRACTION[1] for value in case[:2])
    return case if whirler_ok and all(SUBTILE[0] <= value >> 16 <= SUBTILE[1] for value in case) else None


def game(path):
    """Each case of the file with whether game.exe's pass finds the unit."""
    rig, count = Rig(), 0
    with open(path) as file:
        for line in file.read().splitlines():
            if not line.strip():
                continue
            case = parse(line)
            if case is None:
                sys.exit(f"bad case: {line.strip()}")
            print(*case, "|", rig.run(case))
            count += 1
    if not count:
        sys.exit("no cases")


def compare(game_path, d2d_path):
    """Line-for-line: `N cases, M differ`; exit 1 on a difference or a bad input."""
    def read(path):
        """The file's records, each a case and its answer."""
        with open(path) as file:
            records = [line.strip() for line in file.read().splitlines() if line.strip()]
        for record in records:
            case, sep, after = record.partition(" |")
            if not sep or parse(case) is None or after.strip() not in ("0", "1"):
                sys.exit(f"bad record, {path}: {record}")
        return records
    theirs, ours = read(game_path), read(d2d_path)
    if not theirs or len(theirs) != len(ours):
        sys.exit(f"bad input: {len(theirs)} game lines, {len(ours)} d2d lines")
    differ = [(a, b) for a, b in zip(theirs, ours, strict=True) if a != b]
    for a, b in differ[:10]:
        print(f"game {a}\nd2d  {b}")
    print(f"{len(theirs)} cases, {len(differ)} differ")
    sys.exit(1 if differ else 0)


def inc(count, seed):
    """The frozen cases for the d2d test: the case and game.exe's answer."""
    rig = Rig()
    print("// Stock game.exe 1.14d: Whirlwind's pick (FUN_0056bd10 from do 76's 0x5d969f, radius 5) round the whirler;")
    print(f"// generated by tools/emu/whirlwind_reach.py inc {count} {seed}.")
    print("// whirler_x whirler_y unit_x unit_y (16.16 path coordinates), then 1 when the pick answers the unit")
    print("struct WhirlwindReachCase { unsigned whirler_x, whirler_y, unit_x, unit_y; int found; };")
    print("constexpr WhirlwindReachCase kWhirlwindReachCases[] = {")
    for case in gen(count, seed):
        print(f"    {{ {', '.join(f'{value}u' for value in case)}, {rig.run(case)} }},")
    print("};")


def check(patches=()):
    """The model against game.exe (patched), the unit a monster then a player: (cases run, cases that differ)."""
    rig, run, differ = Rig(patches), 0, 0
    for case in gen(3000, 5):
        run += 1
        try:
            differ += rig.run(case, 1) != model(case) or rig.run(case, 0) != model(case)
        except RuntimeError:                             # a mutant may fault the emulator: caught either way
            if not patches:
                raise
            return run, differ + 1
    return run, differ


def ring_check(patches=()):
    """The pick with a last id at or above the unit's: the wrap answers it (1 when it does)."""
    rig = Rig(patches)
    centre = (1000 << 16) | 0x8000
    e = rig.e
    for path in (rig.whirler_path, rig.unit_path):
        view = e.view("path", path)
        view.x = centre >> 16
        view.x_fraction = centre & 0xFFFF
        view.y = centre >> 16
        view.y_fraction = centre & 0xFFFF
    e.view("unit", rig.unit).type = 1
    try:
        answers = [e.call(PICK, 0, 0, RADIUS, 3, last, 0, ecx=rig.game, edx=rig.whirler, require_return=True)
                   for last in (UNIT_ID - 1, UNIT_ID, UNIT_ID + 1)]
    except RuntimeError:
        return 0
    return int(answers == [rig.unit] * 3)


def mutation_check():
    """game.exe against the model, then each mutant, which must differ somewhere."""
    run, differ = check()
    if not run or differ or not ring_check():
        sys.exit(f"mismatch: {run} cases, {differ} differ, ring {ring_check()}")
    print(f"ok: {run} cases (a monster and a player each), game.exe's Whirlwind finds by whole subtiles within 5 of the whirler's")
    for patches, what in MUTATIONS:
        _, caught = check(patches)
        if not caught and ring_check(patches):
            sys.exit(f"not caught: {what}")
        print(f"caught: {what}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) == 3 and a[0] == "gen":
        if not 0 <= int(a[1]) <= MAX_SEQ:
            sys.exit(f"gen: count 0..{MAX_SEQ}")
        for one in gen(int(a[1]), int(a[2])):
            print(*one)
    elif len(a) == 2 and a[0] == "game":
        game(a[1])
    elif len(a) == 3 and a[0] == "compare":
        compare(a[1], a[2])
    elif len(a) == 3 and a[0] == "inc":
        if not 0 <= int(a[1]) <= MAX_SEQ:
            sys.exit(f"inc: count 0..{MAX_SEQ}")
        inc(int(a[1]), int(a[2]))
    elif a == ["--mutation-check"]:
        mutation_check()
    else:
        sys.exit(USAGE)
