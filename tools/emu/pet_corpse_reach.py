# SPDX-License-Identifier: GPL-3.0-or-later
"""Which corpse Fenris and the cycle vines see in stock game.exe 1.14d: whole subtiles round the pet, not its owner.

    export D2_MPQ_DIR=/path/to/data                                   # its bin/game.exe
    cd tools/emu && .venv/bin/python pet_corpse_reach.py gen 20000 1 > cases.txt   # `kind range px py ox oy cx cy`
    .venv/bin/python pet_corpse_reach.py game cases.txt > game.txt          # each case and `| found`
    ../../build/tests/test_pet_corpse_reach --cases cases.txt | grep ' | ' > d2d.txt
    .venv/bin/python pet_corpse_reach.py compare game.txt d2d.txt          # `N cases, M differ`; exit 1 on a difference
    .venv/bin/python pet_corpse_reach.py inc 1500 1 > ../../tests/pet_corpse_reach_cases.inc
    .venv/bin/python pet_corpse_reach.py --mutation-check                  # the model against game.exe, then 5 mutants caught

Only two thinks search for a corpse with FUN_005d2f80: Fenris's (DruidWolf, FUN_005ed2a0, the call at 0x5ed5c0..0x5ed5c7:
push 10, push the owner, EDX the pet, ECX the game) and the cycle vines' (CycleOfLife, FUN_005ec8c0, 0x5ec9cb..0x5ec9e0:
its Skill1's (MonStats +0x170) Skills +0x64 calc, the aurarangecalc, at FUN_006442a0's level, 5 or less made 5 (0x5eca10)
and 50 or more 50, then the same call). A case runs that slice of the caller for real, from the calc's result on (kind 1)
or from the push of 10 (kind 0), so the centre, the radius and the call are game.exe's: ESI the pet, EBX its owner (the
caller's FUN_0058f0d0), EDI the game, EAX (kind 1) the calc's value, `range` in the case (0 for kind 0).
FUN_005d2f80 runs for real: the centre is the unit in EDX, the pet, at its path's whole subtile (FUN_006488c0 /
FUN_00648900); the stack's owner is never read. The unit finder FUN_0065a950 / FUN_0065ac70 / FUN_0065aa00 runs for real
with its room test FUN_0065a6b0 (the room's rect, FUN_00619730) and its unit test FUN_0065aa40 (filter 0x1002: a monster
in mode 0xc, a corpse; dx^2 + dy^2 <= r^2 on whole subtiles, 0x65aadd), then the first unit found that FUN_00623600 and
FUN_00554200 pass is the answer.
Hooked (inputs and effects, not the claim): the pet's room FUN_00620bb0 and its near list FUN_00619790 (one room of 3200 x
3200 subtiles holding the corpse, the pet and the owner), the corpse tests FUN_00623600 (a usable corpse) and FUN_00554200
(an enemy of the pet), both 1 and both recorded (which corpses they refuse is not this claim), and the finder's memory
FUN_0040b430 / FUN_0040b480 / FUN_0040b4b0.
A case: the kind (0 Fenris, 1 a cycle vine), the vine's calc value, then the pet, its owner and one corpse as 16.16 path
coordinates (path +0 x, +4 y: subtiles in the high word). The answer: 1 when the search returns the corpse.
So the corpse is seen when its whole subtile is within 10 (Fenris) or the clamped calc (the vines) of the pet's whole
subtile; where the owner stands plays no part.
"""
# gaps-runs: 0x5d2f80 0x65a950 0x65ac70 0x65aa00 0x65a6b0 0x619730 0x65aa40 0x6488c0 0x648900
import random
import sys

import emu

USAGE = "usage: pet_corpse_reach.py gen N SEED | game CASES | compare GAME D2D | inc N SEED | --mutation-check"
SEARCH = 0x5D2F80
FENRIS_FROM, FENRIS_TO = 0x5ED5C0, 0x5ED5CC         # push 0xa .. the call's return
VINES_FROM, VINES_TO = 0x5EC9CB, 0x5EC9E5           # cmp eax, 5 .. the call's return (0x5eca10 jumps back in)
FENRIS, VINES = 0, 1
RANGE, SUBTILE = (-3, 60), (100, 3000)              # case bounds: the vine's calc value, a coordinate's subtile
SPAN = 3200                                         # the test room: 3200 x 3200 subtiles
MAX_SEQ = 1_000_000
MUTATIONS = (                            # (patches, what they do)
    (((0x65AADF, b"\x7d"),), "the unit test refuses a corpse on the radius itself (jge for jg)"),
    (((0x5ED5C4, b"\xd3"),), "Fenris searches round its owner (mov edx, ebx for mov edx, esi)"),
    (((0x5ED5C1, b"\x09"),), "Fenris searches 9 round itself, not 10"),
    (((0x5EC9D6, b"\x31"),), "the vines' calc is held to 49, not 50 (the loaded cap)"),
    (((0x6488E9, b"\x0f\xb7\x40\x00"),), "a unit's x read from its fraction word"),
)
EXPECTED = (                             # (address, bytes): the code this oracle runs, as 1.14d has it
    (0x5ED5C0, b"\x6a\x0a\x53\x8b\xd6\x8b\xcf\xe8"),
    (0x5EC9CB, b"\x83\xf8\x05\x7e\x40\x83\xf8\x32\x7c\x05\xb8\x32\x00\x00\x00\x50\x53\x8b\xd6\x8b\xcf\xe8"),
    (0x5ECA10, b"\xb8\x05\x00\x00\x00\xeb\xc3"),
    (0x65AADB, b"\x03\xd8\x3b\xd9\x7f\x3a"),
)


class Rig:
    """A pet, its owner and one corpse in one room, and the caller's search slice, patched if asked."""

    def __init__(self, patches=()):
        """Load game.exe, apply the patches, build the units and hook the callees."""
        self.e = e = emu.Emu()
        if not patches and any(e.read(at, len(data)) != data for at, data in EXPECTED):
            raise SystemExit("pet_corpse_reach: the corpse search's callers or FUN_0065aa40's test aren't where expected in this game.exe")
        for at, data in patches:
            e.mu.mem_write(at, data)
            e.mu.ctl_remove_cache(at, at + len(data))
        self.game, self.room, self.list = e.alloc(0x200), e.alloc(0x200), e.alloc(4)
        self.pet, self.owner, self.corpse = e.alloc(0x100), e.alloc(0x100), e.alloc(0x100)
        self.paths = {unit: e.alloc(0x40) for unit in (self.pet, self.owner, self.corpse)}
        e.w32(self.game + 0x1C, 0x1234)          # the finder's memory pool
        for k, v in enumerate((0, 0, SPAN, SPAN)):   # the room's rect (+0x4c: x, y, width, height; FUN_00619730)
            e.w32(self.room + 0x4C + 4 * k, v)
        e.w32(self.list, self.room)
        for unit, utype, mode, unit_id in ((self.pet, 1, 1, 40), (self.owner, 0, 1, 1), (self.corpse, 1, 0xC, 4)):
            e.w32(unit, utype)
            e.w32(unit + 0x0C, unit_id)
            e.w32(unit + 0x10, mode)
            e.w32(unit + 0x2C, self.paths[unit])
        e.w32(self.room + 0x74, self.corpse)      # the room's list: the corpse, the pet, the owner (+0xe8 next)
        e.w32(self.corpse + 0xE8, self.pet)
        e.w32(self.pet + 0xE8, self.owner)
        self.tested, self.live = [], 0

        def room_of(engine):
            """FUN_00620bb0(unit): the room; the search asks only for the pet's."""
            if engine.arg(0) != self.pet:
                raise RuntimeError(f"room asked of {engine.arg(0):x}")
            return self.room

        def near(engine):
            """FUN_00619790(room, &list, &count): the one room."""
            engine.w32(engine.arg(1), self.list)
            engine.w32(engine.arg(2), 1)
            return 1

        def usable(engine):
            """FUN_00623600(unit): a usable corpse; recorded."""
            self.tested.append(engine.arg(0))
            return 1

        def enemy(engine):
            """FUN_00554200(ECX game, EDX the pet, unit): an enemy of the pet; the pet's own place in it is checked."""
            if engine.mu.reg_read(emu.UC_X86_REG_ECX) != self.game or engine.mu.reg_read(emu.UC_X86_REG_EDX) != self.pet:
                raise RuntimeError("FUN_00554200 without the game and the pet")
            return 1

        def allocate(engine):
            """FUN_0040b430(ECX pool, EDX size, ...): the finder's list."""
            self.live += 1
            return engine.alloc(engine.mu.reg_read(emu.UC_X86_REG_EDX))

        def free(engine):
            """FUN_0040b480(ECX pool, EDX block, ...)."""
            self.live -= 1
            return 0

        def grow(engine):
            """FUN_0040b4b0: never reached with three units (the list starts at 15)."""
            raise RuntimeError("the finder's list grew")

        for at, handler, nstack in ((0x620BB0, room_of, 1), (0x619790, near, 3), (0x623600, usable, 1), (0x554200, enemy, 1),
                                    (0x40B430, allocate, 3), (0x40B480, free, 3), (0x40B4B0, grow, 4)):
            e.hook(at, handler, nstack)

    def run(self, case):
        """1 when the caller's search returns the corpse, else 0."""
        e, mu = self.e, self.e.mu
        kind, value, *coordinates = case
        for unit, (x, y) in zip((self.pet, self.owner, self.corpse), zip(coordinates[::2], coordinates[1::2], strict=True), strict=True):
            e.w32(self.paths[unit], x)
            e.w32(self.paths[unit] + 4, y)
        self.tested.clear()
        sp = emu.STACK + emu.STACK_SIZE - 0x1000
        for register, v in ((emu.UC_X86_REG_ESP, sp), (emu.UC_X86_REG_EBP, sp + 0x100), (emu.UC_X86_REG_EAX, value & 0xFFFFFFFF),
                            (emu.UC_X86_REG_EBX, self.owner), (emu.UC_X86_REG_ESI, self.pet), (emu.UC_X86_REG_EDI, self.game),
                            (emu.UC_X86_REG_ECX, 0), (emu.UC_X86_REG_EDX, 0)):
            mu.reg_write(register, v)
        start, until = (FENRIS_FROM, FENRIS_TO) if kind == FENRIS else (VINES_FROM, VINES_TO)
        try:
            mu.emu_start(start, until, count=400000)
        except emu.UcError as err:
            raise RuntimeError(f"emu fault at {mu.reg_read(emu.UC_X86_REG_EIP):08x}: {err}") from None
        if mu.reg_read(emu.UC_X86_REG_EIP) != until or mu.reg_read(emu.UC_X86_REG_ESP) != sp or self.live:
            raise RuntimeError("the search slice didn't return cleanly")
        found = mu.reg_read(emu.UC_X86_REG_EAX)
        if found not in (0, self.corpse) or self.tested not in ([], [self.corpse]) or (found != 0) != bool(self.tested):
            raise RuntimeError(f"search returned {found:x}, tested {self.tested}")
        return int(found == self.corpse)


def model(case):
    """The rule d2d ports: round the pet's whole subtile, 10 for Fenris, the vine's calc held to 5..50."""
    kind, value, pet_x, pet_y, _owner_x, _owner_y, corpse_x, corpse_y = case
    radius = 10 if kind == FENRIS else min(max(value, 5), 50)
    dx, dy = (corpse_x >> 16) - (pet_x >> 16), (corpse_y >> 16) - (pet_y >> 16)
    return int(dx * dx + dy * dy <= radius * radius)


def gen(count, seed):
    """`count` cases: the owner up to 40 subtiles off the pet, the corpse mostly about the pet's rim, now and then
    beside the owner: (kind, value, px, py, ox, oy, cx, cy)."""
    rng = random.Random(seed)
    for _ in range(count):
        kind = rng.choice((FENRIS, VINES))
        bounds = (4, 5, 6, 10, 49, 50, 51)               # about the clamp's ends, and the stock 10
        value = 0 if kind == FENRIS else rng.randint(*RANGE) if rng.random() < 0.4 else rng.choice(bounds)
        radius = 10 if kind == FENRIS else min(max(value, 5), 50)
        pet = [rng.randint(SUBTILE[0] + 100, SUBTILE[1] - 100) for _ in range(2)]
        owner = [v + rng.randint(-40, 40) for v in pet]
        centre = owner if rng.random() < 0.25 else pet
        if rng.random() < 0.5:                           # about the rim: dy the rim's for dx, give or take one
            dx = rng.randint(-radius - 1, radius + 1)
            dy = int(max(radius * radius - dx * dx, 0) ** 0.5) + rng.choice((-1, 0, 0, 1))
            corpse = [centre[0] + dx, centre[1] + dy * rng.choice((-1, 1))]
        else:
            corpse = [v + rng.randint(-radius - 2, radius + 2) for v in centre]
        yield (kind, value, *((v << 16) | rng.randrange(1 << 16) for v in (*pet, *owner, *corpse)))


def parse(line):
    """A case line's eight numbers, bounded; None for anything else."""
    words = line.split()
    if len(words) != 8 or not words[1].removeprefix("-").isdecimal() or not all(w.isdecimal() for w in words[:1] + words[2:]):
        return None
    kind, value, *coordinates = case = tuple(map(int, words))
    ok = kind in (FENRIS, VINES) and RANGE[0] <= value <= RANGE[1] and (kind == VINES or value == 0)
    return case if ok and all(SUBTILE[0] <= v >> 16 <= SUBTILE[1] for v in coordinates) else None


def game(path):
    """Each case of the file with whether game.exe's search returns the corpse."""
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
    print("// Stock game.exe 1.14d: Fenris's (0x5ed5c0) and the cycle vines' (0x5ec9cb) corpse search FUN_005d2f80;")
    print(f"// generated by tools/emu/pet_corpse_reach.py inc {count} {seed}.")
    print("// kind (0 Fenris, 1 a vine), the vine's calc, pet / owner / corpse x y (16.16 path coordinates), then 1 when found")
    print("struct PetCorpseReachCase { int kind, value; unsigned pet_x, pet_y, owner_x, owner_y, corpse_x, corpse_y; int found; };")
    print("constexpr PetCorpseReachCase kPetCorpseReachCases[] = {")
    for case in gen(count, seed):
        kind, value, *coordinates = case
        print(f"    {{ {kind}, {value}, {', '.join(f'{v}u' for v in coordinates)}, {rig.run(case)} }},")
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
    print(f"ok: {run} cases, game.exe's pets see a corpse by whole subtiles round the pet")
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
