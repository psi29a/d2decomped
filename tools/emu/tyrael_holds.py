# SPDX-License-Identifier: GPL-3.0-or-later
"""Whether Tyrael may leave Duriel's Lair in stock game.exe 1.14d: FUN_0059df50 and its player sweep 0x59df30.

    export D2_MPQ_DIR=/path/to/data                                   # its bin/game.exe and the MPQs
    cd tools/emu && .venv/bin/python tyrael_holds.py gen 20000 1 > cases.txt   # `done portal tx ty n x y where ...`
    .venv/bin/python tyrael_holds.py grid 16 > grid.txt                # one player at every offset -16..16
    .venv/bin/python tyrael_holds.py game cases.txt > game.txt         # each case and `| leaves`
    ../../build/tests/test_tyrael_holds --cases cases.txt | grep ' | ' > d2d.txt
    .venv/bin/python tyrael_holds.py compare game.txt d2d.txt          # `N cases, M differ`; exit 1 on a difference
    .venv/bin/python tyrael_holds.py inc 1500 1 > ../../tests/tyrael_holds_cases.inc
    .venv/bin/python tyrael_holds.py --mutation-check                  # the model against game.exe, then 7 mutants caught

Tyrael's think (NpcStationary, FUN_005e73a0) asks FUN_0059df50(game, Tyrael) at 0x5e74b5 once he has no visitor
(FUN_005ddf20); a non-zero answer lets him leave (FUN_005e7350, then FUN_005ddfc0 mode 0). FUN_0059df50 takes the
game's quest record 0xd (FUN_00543640: game +0x10f4, chained at +0xf4, its data at +0x18). Data +0x3d set (a game
joined done): 1 before the sweep (0x59df68). Data +0xf clear (no portal yet): 0. Else +0x44 = 0, +0x40 = Tyrael, and
FUN_005538d0 walks every player of the game (game +0x1120, 128 buckets chained at +0xe4; one in state 7 playerbody,
FUN_00639df0, is skipped) with the callback 0x59df30: FUN_006416d0(player, Tyrael) < 12 (`cmp eax, 0xc` / `jge` at
0x59df41) sets +0x44. The answer is 1 when no player set it.
FUN_006416d0: each axis's gap between the units' path subtiles (FUN_006488c0 word +2, FUN_00648900 word +6) less
half of each one's size (FUN_00620510: a player 2, a monster its MonStats2 SizeX by FUN_00451fe0), floored at 0,
then (the smaller + twice the larger) / 2.
A case: the record's +0x3d and +0xf, Tyrael's subtile (the middle of it), and one to three players, each at a 16.16
path place (subtile in the high word) and where d2d keeps them (0 this turn's players, 1 one ticked in an earlier turn
who came to the Lair since: World::elsewhere; the first is this turn's; game.exe has one list, so it ignores the
column). The answer: 1 when
FUN_0059df50 answers non-zero (he may leave).
Run for real, nothing hooked: FUN_0059df50, FUN_00543640, FUN_005538d0, FUN_00639df0 (no stat list: alive),
0x59df30, FUN_006416d0, FUN_006488c0 / FUN_00648900, FUN_00620510 and FUN_00451fe0 on game.exe's own tables
(_excel_loader: FUN_00619300 on the MPQs), Tyrael as MonStats row 251 (tyrael1, the Lair's preset).
"""
import random
import sys

import _excel_loader

USAGE = "usage: tyrael_holds.py gen N SEED | grid R | game CASES | compare GAME D2D | inc N SEED | --mutation-check"
MAY_LEAVE, RECORD, SIZE = 0x59DF50, 0x543640, 0x620510
TYRAEL_CLASS = 251                       # MonStats tyrael1 (monster_ids::kTyrael)
HOLD = 12                                # 0x59df41: cmp eax, 0xc
SUBTILE = (100, 3000)                    # case bounds: a coordinate's subtile
SPAN = 40                                # players up to this many subtiles off Tyrael
MAX_SEQ = 1_000_000
MUTATIONS = (                            # (address, bytes, what they do)
    (0x59DF44, b"\x7f", "the sweep holds him at 12 too (jg for jge)"),
    (0x59DF6C, b"\xeb", "+0x3d ignored: the sweep runs in a game joined done"),
    (0x59DF7B, b"\x90\x90", "+0xf ignored: the sweep runs before the portal"),
    (0x6417BA, b"\x90\x90", "FUN_006416d0 takes the player's whole size off (no sar)"),
    (0x6417E1, b"\x90\x90", "FUN_006416d0 doesn't halve its sum"),
    (0x6488E9, b"\x0f\xb7\x40\x00", "the path's x read from its fraction word"),
    (0x55392E, b"\x3d\x01\x00\x00\x00", "the player walk stops after the first bucket"),
)


class Rig:
    """game.exe with its tables, the quest record, Tyrael and three players, patched if asked."""

    def __init__(self, patches=()):
        """Load game.exe's tables, apply the patches, build the units."""
        self.e = e = _excel_loader.Loaders().e
        if not patches and (e.read(0x59DF3C, 10) != b"\xe8\x8f\x37\x0a\x00\x83\xf8\x0c\x7d\x04"
                            or e.read(0x59DF68, 6) != b"\x80\x7e\x3d\x00\x74\x09"
                            or e.read(0x59DF77, 6) != b"\x80\x7e\x0f\x00\x74\x20"
                            or e.read(0x5E74B5, 5) != b"\xe8\x96\x6a\xfb\xff"):
            raise SystemExit("tyrael_holds: FUN_0059df50's tests or its call aren't where expected in this game.exe")
        for at, data in patches:
            e.mu.mem_write(at, data)
            e.mu.ctl_remove_cache(at, at + len(data))
        self.game, self.data = e.alloc(0x2000), e.alloc(0x100)
        other, record, head = e.alloc(0x100), e.alloc(0x100), e.alloc(4)
        e.w32(self.game + 0x10F4, head)          # the record list: another quest's first, then 0xd
        e.w32(head, other)
        e.w32(other, 0xC)
        e.w32(other + 0xF4, record)
        e.w32(record, 0xD)
        e.w32(record + 0x18, self.data)
        self.tyrael, tyrael_path = e.alloc(0x100), e.alloc(0x40)
        e.w32(self.tyrael, 1)                    # a monster, MonStats row 251
        e.w32(self.tyrael + 4, TYRAEL_CLASS)
        e.w32(self.tyrael + 0xC, 77)
        e.w32(self.tyrael + 0x2C, tyrael_path)
        self.tyrael_path = tyrael_path
        self.players = []
        for _ in range(3):
            unit, path = e.alloc(0x100), e.alloc(0x40)
            e.w32(unit + 0x2C, path)             # type 0: a player; no stat list (+0x5c): alive
            self.players.append((unit, path))
        self.sizes = e.call(SIZE, self.players[0][0]), e.call(SIZE, self.tyrael)

    def run(self, case):
        """1 when FUN_0059df50 lets Tyrael leave, 0 when it keeps him."""
        e = self.e
        done, portal, tyrael_x, tyrael_y, players = case
        e.mu.mem_write(self.data + 0xF, bytes([portal]))
        e.mu.mem_write(self.data + 0x3D, bytes([done]))
        e.mu.mem_write(self.data + 0x44, b"\x55")
        e.w32(self.tyrael_path, (tyrael_x << 16) | 0x8000)
        e.w32(self.tyrael_path + 4, (tyrael_y << 16) | 0x8000)
        for bucket in range(0x80):
            e.w32(self.game + 0x1120 + 4 * bucket, 0)
        for index, (x, y, _) in enumerate(players):
            unit, path = self.players[index]
            ident = 3 + 61 * index               # buckets 3, 64, 125: the walk must reach each
            e.w32(unit + 0xC, ident)
            e.w32(path, x)
            e.w32(path + 4, y)
            slot = self.game + 0x1120 + 4 * (ident & 0x7F)
            e.w32(unit + 0xE4, e.r32(slot))
            e.w32(slot, unit)
        return int(e.call(MAY_LEAVE, ecx=self.game, edx=self.tyrael, require_return=True) != 0)


def unit_range(dx, dy, size_a, size_b):
    """FUN_006416d0's distance, as rules::unit_range has it."""
    half = int(size_a / 2) + int(size_b / 2)
    across, down = max(abs(dx) - half, 0), max(abs(dy) - half, 0)
    return (across + down * 2 if across <= down else down + across * 2) // 2


def model(case, sizes=(2, 2)):
    """The rule d2d ports: done, or the portal open and no player within 12 by unit_range on the path subtiles."""
    done, portal, tyrael_x, tyrael_y, players = case
    if done:
        return 1
    held = any(unit_range((x >> 16) - tyrael_x, (y >> 16) - tyrael_y, *sizes) < HOLD for x, y, _ in players)
    return int(portal and not held)


def case_text(case):
    """A case's line."""
    done, portal, tyrael_x, tyrael_y, players = case
    return " ".join(map(str, (done, portal, tyrael_x, tyrael_y, len(players), *(v for p in players for v in p))))


def gen(count, seed):
    """`count` cases: most with the portal open and the game not joined done, players near the 12 rim or out to SPAN."""
    rng = random.Random(seed)
    for _ in range(count):
        tyrael_x = rng.randint(SUBTILE[0] + SPAN, SUBTILE[1] - SPAN)
        tyrael_y = rng.randint(SUBTILE[0] + SPAN, SUBTILE[1] - SPAN)
        players = []
        for index in range(rng.randint(1, 3)):
            span = 16 if rng.random() < 0.7 else SPAN
            x, y = tyrael_x + rng.randint(-span, span), tyrael_y + rng.randint(-span, span)
            where = rng.randint(0, 1) if index else 0
            players.append(((x << 16) | rng.randrange(1 << 16), (y << 16) | rng.randrange(1 << 16), where))
        done = int(rng.random() < 0.1)
        portal = int(rng.random() < 0.85)
        yield done, portal, tyrael_x, tyrael_y, tuple(players)


def grid(reach):
    """One player, this turn's, at every offset -reach..reach from Tyrael, the portal open, the fraction varied."""
    centre = 1000
    for dx in range(-reach, reach + 1):
        for dy in range(-reach, reach + 1):
            fraction = (dx * 7919 + dy * 104729) & 0xFFFF
            yield 0, 1, centre, centre, ((((centre + dx) << 16) | fraction, ((centre + dy) << 16) | (fraction ^ 0xFFFF), 0),)


def parse(line):
    """A case line, bounded; None for anything else."""
    words = line.split()
    if len(words) < 8 or not all(word.isdecimal() for word in words):
        return None
    values = list(map(int, words))
    done, portal, tyrael_x, tyrael_y, count = values[:5]
    if done > 1 or portal > 1 or not 1 <= count <= 3 or len(values) != 5 + 3 * count:
        return None
    players = tuple(tuple(values[5 + 3 * i:8 + 3 * i]) for i in range(count))
    subtiles = [tyrael_x, tyrael_y] + [value >> 16 for x, y, _ in players for value in (x, y)]
    if not all(SUBTILE[0] <= value <= SUBTILE[1] for value in subtiles) or players[0][2] or any(where > 1 for _, _, where in players):
        return None
    return done, portal, tyrael_x, tyrael_y, players


def game(path):
    """Each case of the file with whether game.exe lets Tyrael leave."""
    rig, count = Rig(), 0
    with open(path) as file:
        for line in file.read().splitlines():
            if not line.strip():
                continue
            case = parse(line)
            if case is None:
                sys.exit(f"bad case: {line.strip()}")
            print(case_text(case), "|", rig.run(case))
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
    print("// Stock game.exe 1.14d: whether Tyrael may leave (FUN_0059df50, its sweep 0x59df30, FUN_006416d0 < 12);")
    print(f"// generated by tools/emu/tyrael_holds.py inc {count} {seed}.")
    print("// done (+0x3d), portal (+0xf), Tyrael's subtile, the player count, then three player slots (16.16 x, y and")
    print("// where: 0 this turn's, 1 elsewhere; those past the count unused), then 1 when he may leave")
    print("struct TyraelHoldsPlayer { unsigned x, y; int where; };")
    print("struct TyraelHoldsCase { int done, portal, tyrael_x, tyrael_y, count; TyraelHoldsPlayer players[3]; int leaves; };")
    print("constexpr TyraelHoldsCase kTyraelHoldsCases[] = {")
    for case in gen(count, seed):
        done, portal, tyrael_x, tyrael_y, players = case
        slots = [*players, *([(0, 0, 0)] * (3 - len(players)))]
        rows = ", ".join(f"{{ {x}u, {y}u, {where} }}" for x, y, where in slots)
        print(f"    {{ {done}, {portal}, {tyrael_x}, {tyrael_y}, {len(players)}, {{ {rows} }}, {rig.run(case)} }},")
    print("};")


def check(patches=()):
    """The model against game.exe (patched), the random cases and the grid: (cases run, cases that differ, sizes)."""
    rig, run, differ = Rig(patches), 0, 0
    for case in (*gen(3000, 5), *grid(16)):
        run += 1
        try:
            differ += rig.run(case) != model(case)
        except RuntimeError:                             # a mutant may fault the emulator: caught either way
            if not patches:
                raise
            return run, differ + 1, rig.sizes
    return run, differ, rig.sizes


def mutation_check():
    """game.exe against the model, then each mutant, which must differ somewhere."""
    run, differ, sizes = check()
    if not run or differ or sizes != (2, 2):
        sys.exit(f"mismatch: {run} cases, {differ} differ, sizes (player, Tyrael) {sizes}")
    print(f"ok: {run} cases, game.exe keeps Tyrael while a player is under 12 by FUN_006416d0 (sizes player 2, Tyrael 2)")
    for at, data, what in MUTATIONS:
        _, caught, _ = check(((at, data),))
        if not caught:
            sys.exit(f"not caught: {what}")
        print(f"caught: {what}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) == 3 and a[0] == "gen":
        if not 0 <= int(a[1]) <= MAX_SEQ:
            sys.exit(f"gen: count 0..{MAX_SEQ}")
        for one in gen(int(a[1]), int(a[2])):
            print(case_text(one))
    elif len(a) == 2 and a[0] == "grid":
        if not 0 <= int(a[1]) <= SPAN:
            sys.exit(f"grid: reach 0..{SPAN}")
        for one in grid(int(a[1])):
            print(case_text(one))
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
