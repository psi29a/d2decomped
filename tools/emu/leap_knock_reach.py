# SPDX-License-Identifier: GPL-3.0-or-later
"""Who Leap's landing knocks back in stock game.exe 1.14d: whole subtiles round the leaper, not the distance.

    export D2_MPQ_DIR=/path/to/data                                   # its bin/game.exe
    cd tools/emu && .venv/bin/python leap_knock_reach.py gen 20000 1 > cases.txt   # `radius lx ly ux uy`
    .venv/bin/python leap_knock_reach.py game cases.txt > game.txt          # each case and `| knocked`
    ../../build/tests/test_leap_knock_reach --cases cases.txt | grep ' | ' > d2d.txt
    .venv/bin/python leap_knock_reach.py compare game.txt d2d.txt          # `N cases, M differ`; exit 1 on a difference
    .venv/bin/python leap_knock_reach.py inc 1500 1 > ../../tests/leap_knock_reach_cases.inc
    .venv/bin/python leap_knock_reach.py --mutation-check                  # the model against game.exe, then 4 mutants caught

Leap's do 77 (FUN_005da370), once FUN_005da120 has landed a player (a monster leaper skips it, 0x5da403),
fills a hit record (result 9, +4) and calls FUN_0056bad0 (0x5da443: x 0, y 0, the radius FUN_00646ca0 of the
skill's calc1, Skills +0x138, aurafilter 0, so 0x8583), which walks the units round the leaper with
FUN_0056b7e0 (x and y 0: the centre is the leaper's own subtile, FUN_0045adf0 / FUN_0045ae20) and hands each
one it takes to FUN_0056ba90, the hit. A case: the leaper (a player) and one monster, their 16.16 path
coordinates (path +0 x, +4 y: subtiles in the high word) and the radius. The answer: 1 when the walk hands the
monster to the hit.
Run for real: FUN_0056bad0, the walk FUN_0056b7e0 (its radius test at 0x56b809: a radius of 0 or less takes
nobody), the centre's getters FUN_0045adf0 / FUN_0045ae20, the unit's FUN_006488c0 / FUN_00648900 (the path's
high words) and the distance FUN_006492a0 (dx^2 + dy^2 against radius^2, 0x56b957).
Hooked (inputs and effects, not the claim): the leaper's room FUN_00620bb0 and its near list FUN_00619790 (one
room holding the monster), the room's reach FUN_0056b770 (1: walk_room_reach.py runs it), the aurafilter's unit
test FUN_0056b3e0 (1: which units the hit may take is not this claim), the noAura flag FUN_00457490 (0) and the
hit FUN_0056ba90 (recorded).
So a monster is knocked back when its whole subtile is within the radius of the leaper's whole subtile; its
place inside the subtile plays no part, and a radius of 0 or less knocks back nothing.
"""
import random
import sys

import emu

USAGE = "usage: leap_knock_reach.py gen N SEED | game CASES | compare GAME D2D | inc N SEED | --mutation-check"
BLAST, HIT = 0x56BAD0, 0x56BA90
RADIUS, SUBTILE = (-2, 60), (100, 3000)       # case bounds: the radius, a coordinate's subtile
LEAPER_FRACTION = (0x100, 0xFF00)             # the leaper's place in its subtile (d2d's Leap holds it as floats)
MAX_SEQ = 1_000_000
MUTATIONS = (                            # (patches, what they do)
    (((0x56B957, b"\x7e"),), "the walk refuses a unit on the radius itself (jle for jl)"),
    (((0x56B80E, b"\x8c"),), "the walk takes a radius of 0 (jl for jle)"),
    (((0x6488E9, b"\x0f\xb7\x40\x00"),), "the unit's x read from its fraction word"),
    (((0x648929, b"\x0f\xb7\x40\x02"),), "the unit's y read as its x"),
)


class Rig:
    """A leaper, one monster in one room, and the landing's blast, patched if asked."""

    def __init__(self, patches=()):
        """Load game.exe, apply the patches, build the units and hook the callees."""
        self.e = e = emu.Emu()
        for at, data in patches:
            e.mu.mem_write(at, data)
            e.mu.ctl_remove_cache(at, at + len(data))
        if not patches and (e.read(0x56B954, 5) != b"\x39\x45\xec\x7c\x3e" or e.read(0x56B809, 6) != b"\x83\x7d\x10\x00\x0f\x8e"
                            or e.read(0x5DA443, 5) != b"\xe8\x88\x16\xf9\xff"):
            raise SystemExit("leap_knock_reach: FUN_0056b7e0's tests or do 77's call aren't where expected in this game.exe")
        self.game, self.record = e.alloc(0x100), e.alloc(0x80)
        self.leaper, self.unit = e.alloc(0x100), e.alloc(0x100)
        self.leaper_path, self.unit_path = e.alloc(0x100), e.alloc(0x100)
        self.room, self.rooms = e.alloc(0x100), e.alloc(4)
        e.w32(self.leaper, 0)                     # unit type: a player
        e.w32(self.unit, 1)                       # a monster
        e.w32(self.leaper + 0x2C, self.leaper_path)
        e.w32(self.unit + 0x2C, self.unit_path)
        e.w32(self.room + 0x74, self.unit)        # the room's first unit; its +0xe8 (next) stays 0
        e.w32(self.rooms, self.room)
        e.w32(self.record + 4, 9)                 # do 77's record: result 9
        self.walked = []

        def room_list(engine):
            """FUN_00619790(room, &list, &count): the one room."""
            engine.w32(engine.arg(1), self.rooms)
            engine.w32(engine.arg(2), 1)
            return 0

        def take(engine):
            """The hit: the unit the walk hands it, and the record it was given."""
            if engine.mu.reg_read(emu.UC_X86_REG_ECX) == 0:
                raise RuntimeError("hit without its context")
            self.walked.append(engine.mu.reg_read(emu.UC_X86_REG_EDX))
            return 1

        e.hook(0x620BB0, lambda engine: self.room, 1)
        e.hook(0x619790, room_list, 3)
        e.hook(0x56B770, lambda engine: 1, 0)
        e.hook(0x56B3E0, lambda engine: 1, 1)
        e.hook(0x457490, lambda engine: 0, 0)
        e.hook(HIT, take, 0)

    def run(self, case):
        """1 when the landing's walk round the leaper takes the monster, else 0."""
        e = self.e
        radius, leaper_x, leaper_y, unit_x, unit_y = case
        for path, x, y in ((self.leaper_path, leaper_x, leaper_y), (self.unit_path, unit_x, unit_y)):
            e.w32(path, x)
            e.w32(path + 4, y)
        self.walked.clear()
        e.call(BLAST, 0, 0, radius & 0xFFFFFFFF, self.record, 0, ecx=self.game, edx=self.leaper)
        if self.walked not in ([], [self.unit]):
            raise RuntimeError(f"walk handed {self.walked}")
        return int(bool(self.walked))


def model(case):
    """The rule d2d ports (rules::area_reach on the path subtiles, nobody at a radius of 0 or less)."""
    radius, leaper_x, leaper_y, unit_x, unit_y = case
    dx, dy = (unit_x >> 16) - (leaper_x >> 16), (unit_y >> 16) - (leaper_y >> 16)
    return int(radius > 0 and dx * dx + dy * dy <= radius * radius)


def gen(count, seed):
    """`count` cases, the monster mostly near the rim, a few on the leaper's subtile: (radius, lx, ly, ux, uy)."""
    rng = random.Random(seed)
    for _ in range(count):
        radius = rng.randint(*RADIUS) if rng.random() < 0.1 else rng.randint(1, RADIUS[1])
        centre_x = rng.randint(SUBTILE[0] + 70, SUBTILE[1] - 70)
        centre_y = rng.randint(SUBTILE[0] + 70, SUBTILE[1] - 70)
        span = max(radius, 0) + 2
        unit_x = centre_x + rng.randint(-span, span)
        unit_y = centre_y + rng.randint(-span, span)
        yield (radius, (centre_x << 16) | rng.randint(*LEAPER_FRACTION), (centre_y << 16) | rng.randint(*LEAPER_FRACTION),
               (unit_x << 16) | rng.randrange(1 << 16), (unit_y << 16) | rng.randrange(1 << 16))


def parse(line):
    """A case line's five numbers, bounded; None for anything else."""
    words = line.split()
    if len(words) != 5 or not all(word.removeprefix("-").isdecimal() for word in words[:1]) or not all(w.isdecimal() for w in words[1:]):
        return None
    radius, *coordinates = case = tuple(map(int, words))
    leaper_ok = all(LEAPER_FRACTION[0] <= value & 0xFFFF <= LEAPER_FRACTION[1] for value in coordinates[:2])
    ok = RADIUS[0] <= radius <= RADIUS[1] and leaper_ok
    return case if ok and all(SUBTILE[0] <= value >> 16 <= SUBTILE[1] for value in coordinates) else None


def game(path):
    """Each case of the file with whether game.exe's landing knocks the monster back."""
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
    print("// Stock game.exe 1.14d: Leap's landing blast (FUN_0056bad0 from do 77's 0x5da443) round the leaper;")
    print(f"// generated by tools/emu/leap_knock_reach.py inc {count} {seed}.")
    print("// radius leaper_x leaper_y unit_x unit_y (16.16 path coordinates), then 1 when the walk takes the monster")
    print("struct LeapKnockReachCase { int radius; unsigned leaper_x, leaper_y, unit_x, unit_y; int knocked; };")
    print("constexpr LeapKnockReachCase kLeapKnockReachCases[] = {")
    for case in gen(count, seed):
        radius, *coordinates = case
        print(f"    {{ {radius}, {', '.join(f'{value}u' for value in coordinates)}, {rig.run(case)} }},")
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
    print(f"ok: {run} cases, game.exe's landing knocks back by whole subtiles round the leaper's")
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
        if not 0 <= int(a[1]) <= MAX_SEQ:
            sys.exit(f"inc: count 0..{MAX_SEQ}")
        inc(int(a[1]), int(a[2]))
    elif a == ["--mutation-check"]:
        mutation_check()
    else:
        sys.exit(USAGE)
