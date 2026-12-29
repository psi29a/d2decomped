# SPDX-License-Identifier: GPL-3.0-or-later
"""Who a friendly aura reaches in stock game.exe 1.14d: whole subtiles round its caster, not the distance.

    export D2_MPQ_DIR=/path/to/data                                   # its bin/game.exe
    cd tools/emu && .venv/bin/python friendly_aura_reach.py gen 20000 1 > cases.txt   # `kind radius cx cy tx ty`
    .venv/bin/python friendly_aura_reach.py game cases.txt > game.txt          # each case and `| walked`
    ../../build/tests/test_friendly_aura_reach --cases cases.txt | grep ' | ' > d2d.txt
    .venv/bin/python friendly_aura_reach.py compare game.txt d2d.txt          # `N cases, M differ`; exit 1 on a difference
    .venv/bin/python friendly_aura_reach.py inc 400 1 > ../../tests/friendly_aura_reach_cases.inc
    .venv/bin/python friendly_aura_reach.py --mutation-check                  # the model against game.exe, then 3 mutants caught

A friendly aura's pulse (do 65, FUN_005cf010) walks the units round its caster with FUN_0056b7e0
(0x5cf224: x 0 and y 0, so the walk's centre is the caster's own subtile, FUN_0045adf0 / FUN_0045ae20; the
radius is the aurarangecalc, FUN_00646ca0 of Skills +0x64; check_no_aura 1) and runs FUN_005cedc0, the aura's
state and stats, on each unit it takes. A case: a caster and one other unit, `kind` 0 a player casting on a
monster (the merc in the player's aura), 1 a monster casting on a player (the player in the merc's), their
16.16 path coordinates (path +0 x, +4 y: subtiles in the high word) and the radius. The answer: 1 when the walk
hands the unit to the callback.
Run for real: the walk FUN_0056b7e0, the centre's getters FUN_0045adf0 / FUN_0045ae20, the unit's FUN_006488c0 /
FUN_00648900 (the path's high words) and the distance FUN_006492a0 (dx^2 + dy^2 against radius^2, 0x56b957).
Hooked (inputs and effects, not the claim): the caster's room FUN_00620bb0 and its near list FUN_00619790 (one
room holding the unit), the room's reach FUN_0056b770 (1: walk_room_reach.py runs it, no room refused at a radius
>= 0), the aurafilter's unit test FUN_0056b3e0 (1: d2d's player_takes / aura_takes, aura_filter.py's), the noAura
flag FUN_00457490 (0) and the callback (recorded). The aurafilter passed is 0 (FUN_0056b7e0's default 0x583,
no town test).
So a unit is in a friendly aura when its whole subtile is within the radius of the caster's whole subtile;
its place inside the subtile plays no part.
"""
import random
import sys

import emu

USAGE = "usage: friendly_aura_reach.py gen N SEED | game CASES | compare GAME D2D | inc N SEED | --mutation-check"
WALK, CALLBACK = 0x56B7E0, 0x5AB2A0
KINDS, RADIUS, SUBTILE = (0, 1), (1, 60), (100, 30000)  # case bounds: kind, radius, a coordinate's subtile
MAX_SEQ = 1_000_000
MUTATIONS = (                            # (patches, what they do)
    (((0x56B957, b"\x7e"),), "the walk refuses a unit on the radius itself (jle for jl)"),
    (((0x6488E9, b"\x0f\xb7\x40\x00"),), "the unit's x read from its fraction word"),
    (((0x648929, b"\x0f\xb7\x40\x02"),), "the unit's y read as its x"),
)


class Rig:
    """A caster, one other unit in one room, and the walk, patched if asked."""

    def __init__(self, patches=()):
        """Load game.exe, apply the patches, build the units and hook the callees."""
        self.e = e = emu.Emu()
        for at, data in patches:
            e.mu.mem_write(at, data)
            e.mu.ctl_remove_cache(at, at + len(data))
        if e.read(0x56B954, 5) != b"\x39\x45\xec\x7c\x3e" and not patches:
            raise SystemExit("friendly_aura_reach: FUN_0056b7e0's distance test isn't at 0x56b954 in this game.exe")
        self.game, self.ctx = e.alloc(0x100), e.alloc(0x40)
        self.caster, self.unit = e.alloc(0x100), e.alloc(0x100)
        self.caster_path, self.unit_path = e.alloc(0x100), e.alloc(0x100)
        self.room, self.rooms = e.alloc(0x100), e.alloc(4)
        e.w32(self.caster + 0x2C, self.caster_path)
        e.w32(self.unit + 0x2C, self.unit_path)
        e.w32(self.room + 0x74, self.unit)        # the room's first unit; its +0xe8 (next) stays 0
        e.w32(self.rooms, self.room)
        self.walked = []

        def room_list(engine):
            """FUN_00619790(room, &list, &count): the one room."""
            engine.w32(engine.arg(1), self.rooms)
            engine.w32(engine.arg(2), 1)
            return 0

        def take(engine):
            """The callback: the unit the walk hands it."""
            self.walked.append(engine.mu.reg_read(emu.UC_X86_REG_EDX))
            return 1

        e.hook(0x620BB0, lambda engine: self.room, 1)
        e.hook(0x619790, room_list, 3)
        e.hook(0x56B770, lambda engine: 1, 0)
        e.hook(0x56B3E0, lambda engine: 1, 1)
        e.hook(0x457490, lambda engine: 0, 0)
        e.hook(CALLBACK, take, 0)

    def run(self, case):
        """1 when the walk round the caster takes the unit, else 0."""
        e = self.e
        kind, radius, caster_x, caster_y, unit_x, unit_y = case
        e.w32(self.caster, 0 if kind == 0 else 1)            # unit type: a player, or a monster (the merc)
        e.w32(self.unit, 1 if kind == 0 else 0)
        for path, x, y in ((self.caster_path, caster_x, caster_y), (self.unit_path, unit_x, unit_y)):
            e.w32(path, x)
            e.w32(path + 4, y)
        self.walked.clear()
        e.call(WALK, 0, 0, radius, 0, CALLBACK, self.ctx, 1, 0x6E323C, 0x1F6, ecx=self.game, edx=self.caster)
        if self.walked not in ([], [self.unit]):
            raise RuntimeError(f"walk handed {self.walked}")
        return int(bool(self.walked))


def model(case):
    """The rule d2d ports (rules::area_reach on the path subtiles)."""
    _, radius, caster_x, caster_y, unit_x, unit_y = case
    dx, dy = (unit_x >> 16) - (caster_x >> 16), (unit_y >> 16) - (caster_y >> 16)
    return int(radius > 0 and dx * dx + dy * dy <= radius * radius)


def gen(count, seed):
    """`count` cases, the unit mostly near the rim: (kind, radius, caster x, y, unit x, y)."""
    rng = random.Random(seed)
    for _ in range(count):
        kind, radius = rng.choice(KINDS), rng.randint(*RADIUS)
        centre_x = rng.randint(SUBTILE[0] + 70, SUBTILE[1] - 70)
        centre_y = rng.randint(SUBTILE[0] + 70, SUBTILE[1] - 70)
        span = radius + 2
        unit_x = centre_x + rng.randint(-span, span)
        unit_y = centre_y + rng.randint(-span, span)
        yield (kind, radius, (centre_x << 16) | rng.randrange(1 << 16), (centre_y << 16) | rng.randrange(1 << 16),
               (unit_x << 16) | rng.randrange(1 << 16), (unit_y << 16) | rng.randrange(1 << 16))


def parse(line):
    """A case line's six numbers, bounded; None for anything else."""
    words = line.split()
    if len(words) != 6 or not all(word.isdecimal() for word in words):
        return None
    kind, radius, *coordinates = case = tuple(map(int, words))
    ok = kind in KINDS and RADIUS[0] <= radius <= RADIUS[1]
    return case if ok and all(SUBTILE[0] <= value >> 16 <= SUBTILE[1] for value in coordinates) else None


def game(path):
    """Each case of the file with whether game.exe's walk takes the unit."""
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
    print("// Stock game.exe 1.14d: a friendly aura's walk (FUN_0056b7e0 from do 65's 0x5cf224) round its caster;")
    print(f"// generated by tools/emu/friendly_aura_reach.py inc {count} {seed}.")
    print("// kind radius caster_x caster_y unit_x unit_y (16.16 path coordinates), then 1 when the walk takes the unit")
    print("struct FriendlyAuraReachCase { int kind, radius; unsigned caster_x, caster_y, unit_x, unit_y; int walked; };")
    print("constexpr FriendlyAuraReachCase kFriendlyAuraReachCases[] = {")
    for case in gen(count, seed):
        kind, radius, *coordinates = case
        print(f"    {{ {kind}, {radius}, {', '.join(f'{value}u' for value in coordinates)}, {rig.run(case)} }},")
    print("};")


def check(patches=()):
    """The model against game.exe (patched): (cases run, cases that differ)."""
    rig, run, differ = Rig(patches), 0, 0
    for case in gen(3000, 5):
        run += 1
        try:
            differ += rig.run(case) != model(case)
        except RuntimeError:                             # a mutant may fault the emulator: caught either way
            if not patches:
                raise
            return run, differ + 1
    return run, differ


def mutation_check():
    """game.exe against the model, then each mutant, which must differ somewhere."""
    run, differ = check()
    if not run or differ:
        sys.exit(f"mismatch: {run} cases, {differ} differ")
    print(f"ok: {run} cases, game.exe's walk takes a unit by whole subtiles round the caster's")
    for patches, what in MUTATIONS:
        _, caught = check(patches)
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
        inc(int(a[1]), int(a[2]))
    elif a == ["--mutation-check"]:
        mutation_check()
    else:
        sys.exit(USAGE)
