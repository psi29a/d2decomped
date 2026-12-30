# SPDX-License-Identifier: GPL-3.0-or-later
"""Who the Storm shrine strikes in game.exe as the oracle: its unit search run for real over a hero's side.

    set -o pipefail   # a failed step stops the chain: no compare of partial outputs
    uv run python storm_struck.py gen 30000 1 > cases.txt &&      # a hero's side per line (below)
    uv run python storm_struck.py game < cases.txt > game.txt &&   # each case and `| player merc pet1 pet2 pet3`
    ../../build/tests/test_storm_struck --storm-struck < cases.txt | grep ' | ' > d2d.txt &&
    uv run python storm_struck.py compare game.txt d2d.txt         # `N cases, M differ`; exit 1 on a difference or a bad input
    uv run python storm_struck.py check 3000 1                     # game.exe only: the +0xc6 bit gate, the unit fields read
    inc=../../tests/storm_struck_cases.inc   # the tracked file replaced only on success
    uv run python storm_struck.py inc 2000 1 > "$inc.tmp" && mv "$inc.tmp" "$inc" || rm -f "$inc.tmp"

A case is the shrine's Arg0 (`pct`) and one hero's side: the player (mode, life, room), its merc and three pets
(mode, life, room; mode -1: none), then `noise`, 0..3 units of types 2, 3 and 4 (an object, a missile, an item) in
the rooms. Modes are game.exe's (the player's PlrMode row: 0 DT, 0x11 DD; a monster's MonMode row: 0 DT, 0xc DD).
A room is 0..2, the shrine's near rooms; 3, a room on the level not among them; 4, another level: in no room list
the search walks. The merc is on another level with its player and only then (d2d's merc goes where its player
goes); a pet's is its own. Life is stat 6 in 256ths. A dead player or merc (DT or DD) has life 0: d2d's tests on those
two are life tests, outside this claim; a pet's mode is the claim and takes any life.

FUN_00582da0 (ECX the shrine's context {game, the shrine object, the player who used it}, EDX its row: Arg0 +4,
Arg1 +8 = 2000 as Shrines.txt's Storm) runs for real with its search: FUN_00620bb0 (the shrine's room),
FUN_0065a950 (the record: callback LAB_00582710), FUN_0065ac70 (FUN_0065a6b0's box test, FUN_00619790's near rooms,
FUN_00619730 / FUN_0065a710's room test, each room's units from +0x74 along +0xe8, IsBadCodePtr on the callback,
LAB_00582710 -> FUN_0063ea40 on each), then 0x582e8c..0x582ea0 (type 0 or 1, FUN_005541b0) and the loss
(0x582ea2..0x582ed1), FUN_0065aa00 at the end. Nothing in it reads who owns a unit: every read of a unit's own
memory is recorded and must be +0 (type), +0x10 (mode), +0xc6 (flags byte) or +0xe8 (the room list's next).
Hooked (inputs and side effects, not the claim): the allocator FUN_0040b430 / FUN_0040b480 / FUN_0040b4b0, the stats
FUN_00625480 (the unit's stat 6, the player's level 0xc for the fireballs), the stat add FUN_006272b0 (recorded) and
the fireballs' missile FUN_0059fa30. Each line prints each unit's life after (-1 for none).
d2d's side: storm_side (world/internal.hpp, objects.cpp's Storm) on a Fight::Hero built from the case.
"""
import random
import re
import sys

USAGE = "usage: storm_struck.py gen N SEED | game < CASES | compare GAME D2D | check N SEED | inc N SEED"
FIELDS, OUTS, PETS = 17, 5, 3
LIFE, PCT = (0, 0x7FFFFFFF), (0, 100)
PLAYER_MODES, MONSTER_MODES = 19, 16          # PlrMode.txt / MonMode.txt rows
PLAYER_DEAD, MONSTER_DEAD = (0, 0x11), (0, 0xC)
NEAR, ROOMS = 3, 4                            # rooms 0..2 the near list, 3 another; 4 another level
STORM, STAT_ADD, STAT_GET = 0x582DA0, 0x6272B0, 0x625480
READS = {0x0, 0x10, 0xC6, 0xE8}               # the unit fields the search and the loop may read
UNIT = 0x100


def integer(field):
    """A decimal field as test_storm_struck's `>>` reads it: an optional sign and digits."""
    if not re.fullmatch(r"[+-]?[0-9]+", field):
        return False
    try:
        int(field)
    except ValueError:
        return False
    return True


def signed(value):
    return value - (1 << 32) if value & 0x80000000 else value


def boot():
    import emu
    return emu.Emu()


class Rig:
    def __init__(self, e):
        from unicorn import UC_HOOK_MEM_READ
        self.e = e
        self.game, self.ctx, self.row, self.shrine, self.path = (e.alloc(0x100) for _ in range(5))
        self.rooms = [e.alloc(0x100) for _ in range(ROOMS)]
        self.near = e.alloc(4 * NEAR)
        self.units = [e.alloc(UNIT) for _ in range(1 + 1 + PETS + 3)]   # player, merc, pets, noise
        self.pool = e.alloc(0x4000)
        self.pool_next = self.pool
        e.w32(self.ctx, self.game)
        e.w32(self.ctx + 4, self.shrine)
        e.w32(self.ctx + 8, self.units[0])
        e.w32(self.game + 0x1C, 0x1234)           # the memory pool handed to the allocator (hooked)
        e.w32(self.shrine, 2)                     # an object: its room is its path's +0, its place +0xc / +0x10
        e.w32(self.shrine + 0x2C, self.path)
        e.w32(self.path, self.rooms[0])
        e.w32(self.path + 0xC, 120)
        e.w32(self.path + 0x10, 120)
        e.w32(self.row + 8, 2000)                 # Arg1: Shrines.txt's Storm
        for k, room in enumerate(self.rooms[:NEAR]):
            e.w32(self.near + 4 * k, room)
        for k, room in enumerate(self.rooms):    # rooms side by side, 80 subtiles square (+0x4c x, y, w, h)
            e.w32(room, self.near)
            e.w32(room + 0x24, NEAR)
            e.w32(room + 0x4C, 80 * k)
            e.w32(room + 0x50, 80)
            e.w32(room + 0x54, 80)
            e.w32(room + 0x58, 80)
        self.life, self.added, self.reads, self.seen = {}, [], set(), set()
        hooks = ((0x40B430, self.allocate, 3), (0x40B480, lambda e: 0, 3), (0x40B4B0, self.reallocate, 4),
                 (STAT_GET, self.stat, 3), (STAT_ADD, self.add, 4), (0x59FA30, lambda e: 0, 0))
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)
        e.mu.hook_add(UC_HOOK_MEM_READ, self.read, begin=self.units[0], end=self.units[-1] + UNIT - 1)

    def allocate(self, e):
        from unicorn.x86_const import UC_X86_REG_EDX
        size = e.mu.reg_read(UC_X86_REG_EDX)
        block, self.pool_next = self.pool_next, self.pool_next + ((size + 15) & ~15)
        return block

    def reallocate(self, e):
        raise AssertionError("the search's array grew: more units than a case has")

    def read(self, mu, access, addr, size, value, _):
        for unit in self.units:
            if unit <= addr < unit + UNIT:
                self.reads.add(addr - unit)

    def stat(self, e):
        unit, index = e.arg(0), e.arg(1)
        if index == 6 and unit in self.life:
            return self.life[unit] & 0xFFFFFFFF
        if unit == self.units[0] and index == 0xC:
            return 30
        raise AssertionError(f"stat {index:#x} of {unit:#x}")

    def add(self, e):
        self.added.append((e.arg(0), e.arg(1), signed(e.arg(2)), e.arg(3)))
        return 0

    def run(self, case, flags=(0,) * (2 + PETS)):
        """Each side unit's life after (-1 none); flags: each one's +0xc6 byte."""
        e = self.e
        pct, side, noise = case[0], [tuple(case[1 + 3 * k:4 + 3 * k]) for k in range(2 + PETS)], case[-1]
        e.w32(self.row + 4, pct)
        heads = [0] * ROOMS
        self.life, self.added, self.reads, self.pool_next = {}, [], set(), self.pool

        def place(unit, kind, mode, room, flag):
            e.mu.mem_write(unit, b"\0" * UNIT)
            e.w32(unit, kind)
            e.w32(unit + 0x10, mode)
            e.mu.mem_write(unit + 0xC6, bytes((flag,)))
            if room < ROOMS:                      # 4: another level, in no list
                e.w32(unit + 0xE8, heads[room])
                heads[room] = unit

        for k, (mode, life, room) in enumerate(side):
            if mode < 0:
                continue
            place(self.units[k], 0 if k == 0 else 1, mode, room, flags[k])
            self.life[self.units[k]] = life
        for k in range(noise):
            place(self.units[2 + PETS + k], 2 + k, 1, k % NEAR, 0)
        for k, room in enumerate(self.rooms):
            e.w32(room + 0x74, heads[k])
        e.call(STORM, ecx=self.ctx, edx=self.row, limit=2000000, require_return=True)
        if not self.reads <= READS:
            raise AssertionError(f"a unit field read off the search's: {sorted(hex(r) for r in self.reads - READS)}")
        self.seen |= self.reads
        after = dict(self.life)
        for unit, index, value, last in self.added:
            if index != 6 or last != 0 or unit not in after:
                raise AssertionError(f"an add off a case's life: {unit:#x} {index} {value} {last}")
            after[unit] += value
        return [after.get(self.units[k], -1) if side[k][0] >= 0 else -1 for k in range(2 + PETS)]


def random_case(rng):
    def life():
        whole = rng.choice((rng.randint(0, 20), rng.randint(0, 2000), rng.randint(0, 200000), rng.randint(0, LIFE[1] >> 8)))
        return min(whole * 256 + rng.choice((0, rng.randint(0, 255), 255, 1)), LIFE[1])

    def unit(modes, dead, rooms, absent):
        if absent and rng.random() < 0.25:
            return [-1, 0, 0]
        mode = rng.choice(dead) if rng.random() < 0.2 else rng.randrange(modes)
        room = rng.randrange(NEAR) if rng.random() < 0.8 else rng.randrange(NEAR, rooms)
        return [mode, life(), room]

    case = [rng.choice((50, 50, rng.randint(*PCT)))]
    player = unit(PLAYER_MODES, PLAYER_DEAD, ROOMS + 1, False)
    merc = unit(MONSTER_MODES, MONSTER_DEAD, ROOMS, True)
    if merc[0] >= 0 and player[2] == ROOMS:       # the merc with its player on another level
        merc[2] = ROOMS
    for dead, side in ((PLAYER_DEAD, player), (MONSTER_DEAD, merc)):
        if side[0] in dead:
            side[1] = 0
    case += player + merc
    for _ in range(PETS):
        case += unit(MONSTER_MODES, MONSTER_DEAD, ROOMS + 1, True)
    case.append(rng.randint(0, 3))
    return case


def edges():
    """A pet in each mode and room, at a life with and without a fraction; one with each pct edge."""
    out = []
    for mode in range(-1, MONSTER_MODES):
        for room in range(ROOMS + 1):
            for life in (0, 255, 256, 5119, LIFE[1]):
                if mode < 0 and (life or room):
                    continue
                out.append([50, 1, 25600, 0, -1, 0, 0, mode, life, room, -1, 0, 0, -1, 0, 0, 0])
    for pct in (0, 1, 99, 100):
        out.append([pct, 1, 25600, 0, 1, 51200, 1, 2, 5119, 2, 12, 5119, 0, 1, 1 << 20, 3, 3])
    for mode in range(PLAYER_MODES):              # the player and its merc on another level, a pet here and one there
        for life in (255, 256, 5119, LIFE[1]):
            dead = mode in PLAYER_DEAD
            out.append([50, mode, 0 if dead else life, ROOMS, 1, life, ROOMS, 1, life, 0, 1, life, ROOMS, -1, 0, 0, 1])
    return out


def gen(count, seed):
    rng = random.Random(seed)
    for case in edges():
        print(*case)
    for _ in range(count):
        print(*random_case(rng))


def parse(line):
    field = line.split()
    if len(field) != FIELDS or not all(integer(f) for f in field):
        sys.exit(f"bad case: {line.strip()!r}")
    case = [int(f) for f in field]
    if not PCT[0] <= case[0] <= PCT[1] or not 0 <= case[-1] <= 3:
        sys.exit(f"case out of range: {line.strip()!r}")
    for k in range(2 + PETS):
        mode, life, room = case[1 + 3 * k:4 + 3 * k]
        modes, dead = (PLAYER_MODES, PLAYER_DEAD) if k == 0 else (MONSTER_MODES, MONSTER_DEAD)
        if not (0 if k == 0 else -1) <= mode < modes or not LIFE[0] <= life <= LIFE[1] or not 0 <= room <= ROOMS:
            sys.exit(f"case out of range: {line.strip()!r}")
        if (mode < 0 and (life or room)) or (k < 2 and mode in dead and life):
            sys.exit(f"case out of range: {line.strip()!r}")
    if case[4] >= 0 and (case[6] == ROOMS) != (case[3] == ROOMS):
        sys.exit(f"case out of range (the merc on another level without its player, or here without them): {line.strip()!r}")
    return case


def cases(lines):
    rig = Rig(boot())
    for line in lines:
        if not line.strip():
            continue
        case = parse(line)
        yield case, rig.run(case)


def rows(path):
    out = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            if line.count("|") != 1:
                sys.exit(f"malformed line in {path}: {line.strip()!r}")
            case, result = line.split("|")
            case, result = case.split(), result.split()
            if len(case) != FIELDS or len(result) != OUTS or not all(integer(f) for f in case + result):
                sys.exit(f"malformed line in {path}: {line.strip()!r}")
            parse(" ".join(case))
            out.append((case, result))
    return out


def compare(game_path, d2d_path):
    game_rows, d2d_rows = rows(game_path), rows(d2d_path)
    if not game_rows or len(game_rows) != len(d2d_rows):
        sys.exit(f"empty or unequal: {len(game_rows)} game, {len(d2d_rows)} d2d (an empty file is not a pass)")
    differ = 0
    for (g_case, g_out), (d_case, d_out) in zip(game_rows, d2d_rows, strict=True):
        if g_case != d_case:
            sys.exit(f"cases out of step: game {' '.join(g_case)}, d2d {' '.join(d_case)}")
        if g_out != d_out:
            differ += 1
            if differ <= 20:
                print(f"DIFF {' '.join(g_case)}: game {' '.join(g_out)}, d2d {' '.join(d_out)}")
    print(f"{len(game_rows)} cases, {differ} differ")
    sys.exit(1 if differ else 0)


def check(count, seed):
    """game.exe only: a unit whose +0xc6 bit 0 is set (FUN_005541b0) is never struck, any other bit changes nothing,
    and a pet's life after is a monster's own (the same unit with the merc's slot)."""
    rng = random.Random(f"storm check {seed}")
    rig = Rig(boot())
    struck_pets = 0
    for _ in range(count):
        case = random_case(rng)
        plain = rig.run(case)
        flags = [rng.choice((0, 1, 2, 0x80, 0xFE, 0xFF)) for _ in range(2 + PETS)]
        flagged = rig.run(case, flags)
        for k in range(2 + PETS):
            life = case[2 + 3 * k]
            want = (life if case[1 + 3 * k] >= 0 else -1) if flags[k] & 1 else plain[k]
            if flagged[k] != want:
                sys.exit(f"FAIL +0xc6 {flags[k]:#x} on unit {k}: {case} gave {flagged[k]}, want {want}")
        for k in range(2, 2 + PETS):              # the pet in the merc's slot: the same rule
            mode, life, room = case[1 + 3 * k:4 + 3 * k]
            if mode < 0 or room >= ROOMS:
                continue
            if mode in MONSTER_DEAD and life:     # no merc case (a dead merc has life 0)
                continue
            swapped = list(case)
            swapped[4:7] = [mode, life, room]
            if rig.run(swapped)[1] != plain[k]:
                sys.exit(f"FAIL a pet and the merc differ: {case}")
            struck_pets += plain[k] != life
    if rig.seen != READS:
        sys.exit(f"FAIL the unit fields read: {sorted(hex(r) for r in rig.seen)}")
    print(f"ok: {count} cases, the +0xc6 gate and the pet = merc rule hold; {struck_pets} pets struck; unit fields read: "
          + ", ".join(hex(r) for r in sorted(rig.seen)))


def inc(count, seed):
    rng = random.Random(f"storm struck inc {seed}")
    lines = [" ".join(map(str, case)) for case in edges()]
    while len(lines) < count:
        lines.append(" ".join(map(str, random_case(rng))))
    print("// Stock game.exe 1.14d: who the Storm shrine strikes on a hero's side (FUN_00582da0 with its search,")
    print(f"// FUN_0065ac70 and LAB_00582710, run for real); generated by tools/emu/storm_struck.py inc {count} {seed}.")
    print("// pct, {mode, life, room} for the player, the merc, three pets (mode -1 none), noise | each one's life after")
    print("struct StormStruckCase { int fields[17]; int after[5]; };")
    print("constexpr StormStruckCase kStormStruckCases[] = {")
    for case, after in cases(lines):
        print(f"    {{ {{ {', '.join(map(str, case))} }}, {{ {', '.join(map(str, after))} }} }},")
    print("};")


def main():
    a = sys.argv[1:]
    if not a or (a[0], len(a)) not in {("gen", 3), ("game", 1), ("compare", 3), ("check", 3), ("inc", 3)}:
        sys.exit(USAGE)
    if a[0] in ("gen", "inc", "check") and not all(integer(f) for f in a[1:]):
        sys.exit(USAGE)
    if a[0] == "gen":
        gen(int(a[1]), int(a[2]))
    elif a[0] == "game":
        for case, after in cases(sys.stdin):
            print(*case, "|", *after)
    elif a[0] == "check":
        check(int(a[1]), int(a[2]))
    elif a[0] == "inc":
        inc(int(a[1]), int(a[2]))
    else:
        compare(a[1], a[2])


if __name__ == "__main__":
    main()
