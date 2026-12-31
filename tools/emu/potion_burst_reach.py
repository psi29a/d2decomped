# SPDX-License-Identifier: GPL-3.0-or-later
"""Who a shrine's explosive potion bursts on in stock game.exe 1.14d: whole subtiles round the missile's own.

    export D2_MPQ_DIR=/path/to/data                                   # its bin/game.exe and the MPQs
    cd tools/emu && .venv/bin/python potion_burst_reach.py gen 20000 1 > cases.txt   # `radius mx my ux uy`
    .venv/bin/python potion_burst_reach.py game cases.txt > game.txt         # each case and `| struck`
    ../../build/tests/test_potion_burst_reach --cases cases.txt | grep ' | ' > d2d.txt
    .venv/bin/python potion_burst_reach.py compare game.txt d2d.txt         # `N cases, M differ`; exit 1 on a difference
    .venv/bin/python potion_burst_reach.py inc 1500 1 > ../../tests/potion_burst_reach_cases.inc
    .venv/bin/python potion_burst_reach.py --mutation-check                 # the model against game.exe, then 4 mutants caught

The Exploding Shrine's potions (missile explosivepotion, pSrvHitFunc 3) go off where their Range runs out:
hit 3, FUN_005a9f90, with 0 (its end; a touch bursts nothing) calls FUN_005a9e10, which takes the radius from
the row's sHitPar1 (+0x4c) when it isn't 0 (0x5a9e6d: a negative one kept), the centre from the missile's
path (FUN_006488c0 / FUN_00648900: its whole subtile), fills a record (FUN_005a89a0) and calls FUN_0056bad0
(0x5a9f74: ECX game, EDX the owner, x, y, radius, record, aurafilter 0, so 0x8583), which walks the units with
FUN_0056b7e0 round (x, y) and hands each it takes to FUN_0056ba90, the hit. A case: the potion and one
monster, their 16.16 path coordinates (subtiles in the high word), and the row's sHitPar1 (-2..60, not 0:
0 takes the skill's calc instead, which a shrine's potion is not traced for). The answer: 1 when the walk
hands the monster to the hit.
Run for real: FUN_005a9f90, FUN_005a9e10 (game.exe's tables loaded, the stock explosivepotion row, its
sHitPar1 set per case), FUN_0056bad0, the walk FUN_0056b7e0 (a radius of 0 or less takes nobody, 0x56b80d),
the path getters FUN_006488c0 / FUN_00648900 and the distance FUN_006492a0 (dx^2 + dy^2 against radius^2,
0x56b957).
Hooked (inputs and effects, not the claim): the owner FUN_00552fd0 (a player), the record FUN_005a89a0, the
owner's room FUN_00620bb0 and its near list FUN_00619790 (one room holding the monster), the room's reach
FUN_0056b770 (1), the aurafilter's unit test FUN_0056b3e0 (1: which units the hit may take is not this
claim), the noAura flag FUN_00457490 (0) and the hit FUN_0056ba90 (recorded).
So a monster is struck when its whole subtile is within the radius of the potion's whole subtile; neither
one's place inside its subtile plays a part, and a radius under 0 strikes nothing.
"""
import random
import sys

import emu
import skill_tips

USAGE = "usage: potion_burst_reach.py gen N SEED | game CASES | compare GAME D2D | inc N SEED | --mutation-check"
HIT3, HIT = 0x5A9F90, 0x56BA90
EXPLOSIVE_POTION = 45                         # Missiles.txt Id (stock sHitPar1 3)
RADIUS, SUBTILE = (-2, 60), (100, 3000)       # case bounds: sHitPar1 (0 refused), a coordinate's subtile
MISSILE_FRACTION = (0x100, 0xFF00)            # the potion's place in its subtile (d2d's missiles fly as floats)
MAX_SEQ = 1_000_000
MUTATIONS = (                            # (patches, what they do)
    (((0x56B957, b"\x7e"),), "the walk refuses a unit on the radius itself (jle for jl)"),
    (((0x56B80D, b"\x90" * 6),), "the walk takes a radius under 0 (its test at 0x56b80d dropped)"),
    (((0x6488E9, b"\x0f\xb7\x40\x00"),), "the path's x read from its fraction word"),
    (((0x648929, b"\x0f\xb7\x40\x02"),), "the path's y read as its x"),
)


class Rig:
    """game.exe's tables, a potion, its owner and one monster in one room; patched if asked."""

    def __init__(self, patches=()):
        """Boot the tables, find the explosivepotion row, apply the patches, build the units and hook the callees."""
        self.e = e = skill_tips.boot()
        if e.read(0x56B954, 5) != b"\x39\x45\xec\x7c\x3e" or e.read(0x56B809, 6) != b"\x83\x7d\x10\x00\x0f\x8e" \
                or e.read(0x5A9F74, 5) != b"\xe8\x57\x1b\xfc\xff" or e.read(0x5A9E63, 5) != b"\x8b\x7f\x4c\x85\xff":
            raise SystemExit("potion_burst_reach: FUN_0056b7e0's tests or FUN_005a9e10's reads aren't where expected")
        for at, data in patches:
            e.mu.mem_write(at, data)
            e.mu.ctl_remove_cache(at, at + len(data))
        tables = e.r32(0x744304)
        rows, count = e.r32(tables + 0xB64), e.r32(tables + 0xB6C)
        found = [i for i in range(count) if e.r32(rows + i * 0x1A4) == EXPLOSIVE_POTION and e.r16(rows + i * 0x1A4 + 0xE) == 3]
        if len(found) != 1:
            raise SystemExit("potion_burst_reach: no explosivepotion row (Id 45, pSrvHitFunc 3) in the tables")
        self.row_id, self.row = found[0], rows + found[0] * 0x1A4
        self.game, self.owner = e.alloc(0x100), e.alloc(0x100)
        self.missile, self.unit = e.alloc(0x100), e.alloc(0x100)
        self.missile_path, self.unit_path = e.alloc(0x100), e.alloc(0x100)
        self.room, self.rooms = e.alloc(0x100), e.alloc(4)
        e.w32(self.owner, 0)                      # unit type: a player (the shrine's operator)
        e.w32(self.missile, 3)                    # a missile, of the potion's row
        e.w32(self.missile + 4, self.row_id)
        e.w32(self.missile + 0x2C, self.missile_path)
        e.w32(self.unit, 1)                       # a monster
        e.w32(self.unit + 0x2C, self.unit_path)
        e.w32(self.room + 0x74, self.unit)        # the room's first unit; its +0xe8 (next) stays 0
        e.w32(self.rooms, self.room)
        self.walked = []

        def room_of(engine):
            """FUN_00620bb0(unit): the walk asks for the owner's room."""
            if engine.arg(0) != self.owner:
                raise RuntimeError("room asked for another unit")
            return self.room

        def room_list(engine):
            """FUN_00619790(room, &list, &count): the one room."""
            engine.w32(engine.arg(1), self.rooms)
            engine.w32(engine.arg(2), 1)
            return 0

        def take(engine):
            """The hit: the unit the walk hands it."""
            if engine.mu.reg_read(emu.UC_X86_REG_ECX) == 0:
                raise RuntimeError("hit without its context")
            self.walked.append(engine.mu.reg_read(emu.UC_X86_REG_EDX))
            return 1

        e.hook(0x552FD0, lambda engine: self.owner, 0)
        e.hook(0x5A89A0, lambda engine: 0, 3)
        e.hook(0x620BB0, room_of, 1)
        e.hook(0x619790, room_list, 3)
        e.hook(0x56B770, lambda engine: 1, 0)
        e.hook(0x56B3E0, lambda engine: 1, 1)
        e.hook(0x457490, lambda engine: 0, 0)
        e.hook(HIT, take, 0)

    def run(self, case):
        """1 when the potion's end-of-range burst takes the monster, else 0."""
        e = self.e
        radius, missile_x, missile_y, unit_x, unit_y = case
        e.w32(self.row + 0x4C, radius & 0xFFFFFFFF)
        for path, x, y in ((self.missile_path, missile_x, missile_y), (self.unit_path, unit_x, unit_y)):
            e.w32(path, x)
            e.w32(path + 4, y)
        self.walked.clear()
        e.call(HIT3, 0, ecx=self.game, edx=self.missile)
        if self.walked not in ([], [self.unit]):
            raise RuntimeError(f"walk handed {self.walked}")
        return int(bool(self.walked))


def model(case):
    """The rule d2d ports (rules::area_reach on the path subtiles, nobody at a radius under 0)."""
    radius, missile_x, missile_y, unit_x, unit_y = case
    dx, dy = (unit_x >> 16) - (missile_x >> 16), (unit_y >> 16) - (missile_y >> 16)
    return int(radius > 0 and dx * dx + dy * dy <= radius * radius)


def gen(count, seed):
    """`count` cases, the monster mostly near the rim, a few on the potion's subtile: (radius, mx, my, ux, uy)."""
    rng = random.Random(seed)
    for _ in range(count):
        radius = rng.choice((-2, -1)) if rng.random() < 0.05 else rng.randint(1, RADIUS[1])
        centre_x = rng.randint(SUBTILE[0] + 70, SUBTILE[1] - 70)
        centre_y = rng.randint(SUBTILE[0] + 70, SUBTILE[1] - 70)
        span = max(radius, 0) + 2
        unit_x = centre_x + rng.randint(-span, span)
        unit_y = centre_y + rng.randint(-span, span)
        yield (radius, (centre_x << 16) | rng.randint(*MISSILE_FRACTION), (centre_y << 16) | rng.randint(*MISSILE_FRACTION),
               (unit_x << 16) | rng.randrange(1 << 16), (unit_y << 16) | rng.randrange(1 << 16))


def parse(line):
    """A case line's five numbers, bounded; None for anything else."""
    words = line.split()
    if len(words) != 5 or not words[0].removeprefix("-").isdecimal() or not all(w.isdecimal() for w in words[1:]):
        return None
    radius, *coordinates = case = tuple(map(int, words))
    missile_ok = all(MISSILE_FRACTION[0] <= value & 0xFFFF <= MISSILE_FRACTION[1] for value in coordinates[:2])
    ok = RADIUS[0] <= radius <= RADIUS[1] and radius != 0 and missile_ok
    return case if ok and all(SUBTILE[0] <= value >> 16 <= SUBTILE[1] for value in coordinates) else None


def game(path):
    """Each case of the file with whether game.exe's burst strikes the monster."""
    with open(path) as file:
        cases = []
        for line in file.read().splitlines():
            if not line.strip():
                continue
            case = parse(line)
            if case is None:
                sys.exit(f"bad case: {line.strip()}")
            cases.append(case)
    if not cases:
        sys.exit("no cases")
    rig = Rig()
    for case in cases:
        print(*case, "|", rig.run(case))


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
    print("// Stock game.exe 1.14d: an explosive potion's burst (hit 3 FUN_005a9f90 -> FUN_005a9e10 -> FUN_0056bad0)")
    print(f"// round the potion; generated by tools/emu/potion_burst_reach.py inc {count} {seed}.")
    print("// radius (sHitPar1) missile_x missile_y unit_x unit_y (16.16 path coordinates), then 1 when the walk takes the monster")
    print("struct PotionBurstReachCase { int radius; unsigned missile_x, missile_y, unit_x, unit_y; int struck; };")
    print("constexpr PotionBurstReachCase kPotionBurstReachCases[] = {")
    for case in gen(count, seed):
        radius, *coordinates = case
        print(f"    {{ {radius}, {', '.join(f'{value}u' for value in coordinates)}, {rig.run(case)} }},")
    print("};")


def check(rig):
    """The model against the rig's game.exe: (cases run, cases that differ)."""
    run, differ = 0, 0
    for case in gen(3000, 5):
        run += 1
        try:
            differ += rig.run(case) != model(case)
        except (RuntimeError, emu.UcError):              # a mutant may fault the emulator: caught either way
            return run, differ + 1
    return run, differ


def mutation_check():
    """game.exe against the model, then each mutant, which must differ somewhere."""
    run, differ = check(Rig())
    if not run or differ:
        sys.exit(f"mismatch: {run} cases, {differ} differ")
    print(f"ok: {run} cases, game.exe's potion bursts by whole subtiles round the potion's")
    for patches, what in MUTATIONS:
        _, caught = check(Rig(patches))
        if not caught:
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
