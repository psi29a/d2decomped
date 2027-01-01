# SPDX-License-Identifier: GPL-3.0-or-later
"""How far Dragon Flight reaches in stock game.exe 1.14d: its start's whole subtiles, and no test at the flight.

    export D2_MPQ_DIR=/path/to/data                                   # its bin/game.exe and the MPQs
    cd tools/emu && .venv/bin/python dragon_flight_reach.py gen 20000 1 > cases.txt   # `radius cx cy sx sy fx fy`
    .venv/bin/python dragon_flight_reach.py game cases.txt > game.txt         # each case and `| started flew`
    ../../build/tests/test_dragon_flight_reach --cases cases.txt | grep ' | ' > d2d.txt
    .venv/bin/python dragon_flight_reach.py compare game.txt d2d.txt         # `N cases, M differ`; exit 1 on a difference
    .venv/bin/python dragon_flight_reach.py inc 1500 1 > ../../tests/dragon_flight_reach_cases.inc
    .venv/bin/python dragon_flight_reach.py --mutation-check                 # the model against game.exe, then 4 mutants caught

Dragon Flight (Skills.txt Id 275) starts with srvstfunc 12, FUN_005c9030, Telekinesis's start too: its target
(FUN_00553540), the range FUN_00646ca0 of the row's aurarangecalc (+0x64), and FUN_006492a0's squared distance
between the caster's path subtile and the target's (FUN_006488c0 / FUN_00648900, the high words) against the
range squared (0x5c9166: farther fails the start). Its do, 52, FUN_005d7850, runs on each event of the
sequence: a row (unit +0x38 >> 8) that is even flies (FUN_0056d2c0's spot of the target, the level's Teleport
type, FUN_00554ea0 at 0x5d7928) with no range test of its own; an odd one kicks. A case: the range, then the
caster's, the target's at the start and the target's at the flight (16.16 path coordinates, subtiles in the
high word). The answer: whether the start takes it, and whether the flight's FUN_00554ea0 is called after it.
Run for real: FUN_005c9030 on the stock Dragon Flight row, FUN_006492a0, the path getters FUN_006488c0 /
FUN_00648900, FUN_005d7850's even-row branch.
Hooked (inputs and effects, not the claim): the target FUN_00553540 (a monster), the range FUN_00646ca0 (the
case's; `--mutation-check` also runs the stock row's own, 27 at level 1), hostility FUN_00554200 (1), the rooms
FUN_00620bb0 and their town test FUN_0061ab00 (not a town), the target's spot FUN_0056d2c0 (its path subtile),
the room's level FUN_0061a1b0 and its Levels row FUN_0061db70 (Teleport 1), and the flight FUN_00554ea0
(recorded).
So a monster is taken when its whole subtile is within the range of the caster's, a negative range squared as
any other, and once started the flight goes wherever the target has gone.
"""
import random
import sys

import emu
import skill_tips

USAGE = "usage: dragon_flight_reach.py gen N SEED | game CASES | compare GAME D2D | inc N SEED | --mutation-check"
START, DO, FLY = 0x5C9030, 0x5D7850, 0x554EA0
DRAGON_FLIGHT, LEVEL = 275, 1
RADIUS, SUBTILE = (-2, 60), (100, 3000)       # case bounds: the range, a coordinate's subtile
STOCK_RANGE = 27                              # Param7 (aurarangecalc par7), level 1
MAX_SEQ = 1_000_000
MUTATIONS = (                                 # (patches, what they do)
    (((0x5C9169, b"\x0f\x8d"),), "the start refuses a target on the range itself (jge for jg)"),
    (((0x5C9169, b"\x90" * 6),), "the start takes a target at any range (its test at 0x5c9166 dropped)"),
    (((0x6488E9, b"\x0f\xb7\x40\x00"),), "the path's x read from its fraction word"),
    (((0x648929, b"\x0f\xb7\x40\x02"),), "the path's y read as its x"),
)


class Rig:
    """game.exe's tables, a caster and a monster target; patched if asked."""

    def __init__(self, patches=(), real_range=False):
        """Boot the tables, check the row and the reads, apply the patches, build the units and hook the callees."""
        self.e = e = skill_tips.boot()
        if e.read(0x5C9161, 5) != b"\xe8\x3a\x01\x08\x00" or e.read(0x5C9166, 9) != b"\x3b\xc3\x5b\x0f\x8f\xdb\xfe\xff\xff" \
                or e.read(0x5D7928, 5) != b"\xe8\x73\xd5\xf7\xff":
            raise SystemExit("dragon_flight_reach: FUN_005c9030's test or FUN_005d7850's flight isn't where expected")
        for at, data in patches:
            e.mu.mem_write(at, data)
            e.mu.ctl_remove_cache(at, at + len(data))
        tables = e.r32(0x744304)
        if e.r32(tables + 0xBA0) <= DRAGON_FLIGHT:
            raise SystemExit("dragon_flight_reach: tables not loaded")
        row = e.r32(tables + 0xB98) + DRAGON_FLIGHT * 0x23C
        self.calc_at = e.r32(row + 0x64)
        self.game, self.caster, self.target = e.alloc(0x200), e.alloc(0x200), e.alloc(0x200)
        self.caster_path, self.target_path, self.level_row = e.alloc(0x100), e.alloc(0x100), e.alloc(0x100)
        e.w32(self.caster, 0)                     # a player
        e.w32(self.caster + 0x2C, self.caster_path)
        e.w32(self.target, 1)                     # a monster
        e.w32(self.target + 0x2C, self.target_path)
        e.mu.mem_write(self.level_row + 4, b"\x01")   # Levels.txt Teleport 1
        self.radius, self.flown = 0, []

        def target(engine):
            """FUN_00553540(game, caster): the monster."""
            if (engine.arg(0), engine.arg(1)) != (self.game, self.caster):
                raise RuntimeError("target asked with other args")
            return self.target

        def calc(engine):
            """FUN_00646ca0(caster, calc, skill, level): the case's range."""
            if (engine.arg(0), engine.arg(1), engine.arg(2), engine.arg(3)) != (self.caster, self.calc_at, DRAGON_FLIGHT, LEVEL):
                raise RuntimeError("range asked with other args")
            return self.radius & 0xFFFFFFFF

        def room(engine):
            """FUN_00620bb0(unit): its room."""
            if engine.arg(0) not in (self.caster, self.target):
                raise RuntimeError("room of another unit")
            return 0x1111 if engine.arg(0) == self.caster else 0x2222

        def spot(engine):
            """FUN_0056d2c0(ECX game, EDX caster, &x, &y): the target's path subtile."""
            engine.w32(engine.arg(0), engine.r32(self.target_path) >> 16)
            engine.w32(engine.arg(1), engine.r32(self.target_path + 4) >> 16)
            return 1

        def fly(engine):
            """FUN_00554ea0: the flight, recorded."""
            if engine.mu.reg_read(emu.UC_X86_REG_EDX) != self.caster:
                raise RuntimeError("flight of another unit")
            self.flown.append((engine.arg(1), engine.arg(2)))
            return 1

        e.hook(0x553540, target, 2)
        if not real_range:
            e.hook(0x646CA0, calc, 4)
        e.hook(0x554200, lambda engine: 1, 1)
        e.hook(0x620BB0, room, 1)
        e.hook(0x61AB00, lambda engine: 0, 1)
        e.hook(0x56D2C0, spot, 2)
        e.hook(0x61A1B0, lambda engine: 1, 1)
        e.hook(0x61DB70, lambda engine: self.level_row, 1)
        e.hook(FLY, fly, 5)

    def run(self, case):
        """(started, flew): the start on the target's first spot, then the flight's row on its second."""
        e = self.e
        self.radius, caster_x, caster_y, start_x, start_y, flight_x, flight_y = case
        e.w32(self.caster_path, caster_x)
        e.w32(self.caster_path + 4, caster_y)
        e.w32(self.target_path, start_x)
        e.w32(self.target_path + 4, start_y)
        self.flown.clear()
        started = e.call(START, DRAGON_FLIGHT, LEVEL, ecx=self.game, edx=self.caster, limit=2_000_000)
        if e.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC or started not in (0, 1):
            raise RuntimeError("the start did not return 0 or 1")
        if not started:
            return 0, 0
        e.w32(self.target_path, flight_x)
        e.w32(self.target_path + 4, flight_y)
        e.w32(self.caster + 0x38, 0)              # an even row: the flight
        e.call(DO, DRAGON_FLIGHT, LEVEL, ecx=self.game, edx=self.caster, limit=2_000_000, require_return=True)
        if self.flown not in ([], [(flight_x >> 16, flight_y >> 16)]):
            raise RuntimeError(f"flew to {self.flown}")
        return 1, int(bool(self.flown))


def model(case):
    """The rule d2d ports: the start's squared subtile distance against the range squared; the flight always."""
    radius, caster_x, caster_y, start_x, start_y, _, _ = case
    dx, dy = (start_x >> 16) - (caster_x >> 16), (start_y >> 16) - (caster_y >> 16)
    taken = int(dx * dx + dy * dy <= radius * radius)
    return taken, taken


def gen(count, seed):
    """`count` cases, the target mostly near the rim, a third of them gone elsewhere by the flight."""
    rng = random.Random(seed)
    for _ in range(count):
        radius = rng.randint(RADIUS[0], 0) if rng.random() < 0.05 else rng.randint(1, RADIUS[1])
        caster_x = rng.randint(SUBTILE[0] + 80, SUBTILE[1] - 80)
        caster_y = rng.randint(SUBTILE[0] + 80, SUBTILE[1] - 80)
        span = abs(radius) + 2
        start_x, start_y = caster_x + rng.randint(-span, span), caster_y + rng.randint(-span, span)
        flight_x, flight_y = start_x, start_y
        if rng.random() < 0.3:
            flight_x, flight_y = start_x + rng.randint(-8, 8), start_y + rng.randint(-8, 8)
        start_frac = (rng.randrange(1 << 16), rng.randrange(1 << 16))
        flight_frac = start_frac if (flight_x, flight_y) == (start_x, start_y) else (rng.randrange(1 << 16), rng.randrange(1 << 16))
        yield (radius, (caster_x << 16) | rng.randrange(1 << 16), (caster_y << 16) | rng.randrange(1 << 16),
               (start_x << 16) | start_frac[0], (start_y << 16) | start_frac[1],
               (flight_x << 16) | flight_frac[0], (flight_y << 16) | flight_frac[1])


def parse(line):
    """A case line's seven numbers, bounded; None for anything else."""
    words = line.split()
    if len(words) != 7 or not words[0].removeprefix("-").isdecimal() or not all(w.isdecimal() for w in words[1:]):
        return None
    radius, *coordinates = case = tuple(map(int, words))
    ok = RADIUS[0] <= radius <= RADIUS[1]
    return case if ok and all(value < 1 << 32 and SUBTILE[0] <= value >> 16 <= SUBTILE[1] for value in coordinates) else None


def game(path):
    """Each case of the file with whether game.exe's start takes it and the flight goes."""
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
        print(*case, "|", *rig.run(case))


def compare(game_path, d2d_path):
    """Line-for-line: `N cases, M differ`; exit 1 on a difference or a bad input."""
    def read(path):
        """The file's records, each a case and its two answers."""
        with open(path) as file:
            records = [line.strip() for line in file.read().splitlines() if line.strip()]
        for record in records:
            case, sep, after = record.partition(" |")
            if not sep or parse(case) is None or after.split() not in (["0", "0"], ["1", "0"], ["1", "1"]):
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
    """The frozen cases for the d2d test: the case and game.exe's answers."""
    rig = Rig()
    print("// Stock game.exe 1.14d: Dragon Flight's start (srvstfunc 12, FUN_005c9030) and its flight (do 52, FUN_005d7850's")
    print(f"// even row); generated by tools/emu/dragon_flight_reach.py inc {count} {seed}.")
    print("// range caster_x caster_y start_x start_y flight_x flight_y (16.16 path coordinates), then started, flew")
    print("struct DragonFlightReachCase { int radius; unsigned caster_x, caster_y, start_x, start_y, flight_x, flight_y; int started, flew; };")
    print("constexpr DragonFlightReachCase kDragonFlightReachCases[] = {")
    for case in gen(count, seed):
        radius, *coordinates = case
        started, flew = rig.run(case)
        print(f"    {{ {radius}, {', '.join(f'{value}u' for value in coordinates)}, {started}, {flew} }},")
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


def stock_range():
    """The stock row's own range (FUN_00646ca0 for real): a target 27 subtiles off taken, 28 not."""
    rig = Rig(real_range=True)
    at = (1000 << 16) | 0x8000
    for off, want in ((STOCK_RANGE, (1, 1)), (STOCK_RANGE + 1, (0, 0))):
        far = at + (off << 16)
        if rig.run((0, at, at, far, at, far, at)) != want:
            sys.exit(f"stock range: {off} subtiles off not {want}")
    print(f"ok: the stock row reaches {STOCK_RANGE} subtiles at level {LEVEL}, not {STOCK_RANGE + 1}")


def mutation_check():
    """game.exe against the model, then each mutant, which must differ somewhere."""
    stock_range()
    run, differ = check(Rig())
    if not run or differ:
        sys.exit(f"mismatch: {run} cases, {differ} differ")
    print(f"ok: {run} cases, game.exe's Dragon Flight starts by whole subtiles and flies wherever the target went")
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
