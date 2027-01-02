# SPDX-License-Identifier: GPL-3.0-or-later
"""Does a mercenary's melee blow land on its foe? game.exe 1.14d's monster action event on a wall map.

The d2d side is tests/game/test_merc_hit_reach.cpp (`--merc-hit`: the real Fight::merc_turn at the A1
action frame). The cases are tools/emu/player_reach.py's (`id px py mx my msize mwalk range nwalls x y word
...`, subtiles): here the mercenary (MonStats2 SizeX 2, as every hireling row) at (px, py), one monster of
SizeX `msize` at (mx, my), `range` the mercenary's MonStats2 MeleeRng (act2hire 2, act5hire1 / act5hire2 0),
then the wall subtiles and their collision words. `mwalk` isn't read: this reach takes a fixed `extra`.

    python3 player_reach.py gen N SEED > cases.tsv
    python3 merc_hit_reach.py game cases.tsv > game.tsv     # `id 1`: the blow reaches the monster
    test_merc_hit_reach --merc-hit cases.tsv | grep -E '^[0-9]+ -?[0-9]+$' > d2d.tsv
    python3 player_reach.py compare game.tsv d2d.tsv          # `N cases, M differ`
    python3 merc_hit_reach.py --mutation-check cases.tsv      # 4 mutants caught

A monster's action event with no skill of its mode (FUN_005a7670, no missile from FUN_005a6d50) builds the
blow's record with FUN_005a5490 (0x5a777b): FUN_0057ec10(game, unit; target, 0, 0) at 0x5a54c3, then
FUN_0057dbf0; then FUN_0057d4f0(game, unit; target, 0) at 0x5a7792. The skills' dos go the same way: Attack
(do 1, FUN_0056f070: 0x56f151 / 0x56f1da), Bash and Stun (do 2, FUN_0056f1f0: 0x56f44a), Jab (do 7,
FUN_005db2d0: 0x5db36c / 0x5db3f8). Both ask FUN_00622c40(unit, target, extra) with `extra` 3 for an
attacker of type 1, a monster (0x57ec82..0x57ec8e, 0x57d575..0x57d584; 1 for a player). A hireling is a
monster. Out of reach FUN_0057d4f0 drops the record (FUN_0057c9f0 at 0x57d678) and nothing lands. The line
printed: `id 1` when FUN_0057d4f0 reaches FUN_0057cee0 with the monster, else `id 0`.

What runs for real: FUN_005a5490, FUN_0057ec10, FUN_0057d4f0, FUN_00622c40, FUN_00463860 (a small MonStats
table), FUN_00641530 (the unit distance), FUN_00622aa0 -> FUN_00622920 -> FUN_0064e260 (the line over the
room's collision words, mask 0x804). Hooked (inputs and side effects, not the claim): FUN_00553540 (the
unit's target: the monster), FUN_00681ef0 (memset), FUN_0057ec10's rolls (FUN_00554200 a foe, FUN_005a4ee0
may be struck, FUN_0057d9b0 the to-hit passes, FUN_0057dfb0 no block, FUN_00639df0 0), FUN_0057dbf0 (puts the
record on the mercenary's list at +0xac, as FUN_0057d4f0's search reads it), what FUN_0057d4f0 does on the
land path (FUN_0057c6c0, FUN_00621e40, FUN_00623c20, FUN_0057d3d0, FUN_005c0c30, FUN_005d10c0, FUN_0057cee0,
FUN_0057c9f0), a unit's room FUN_00620bb0 (the one room), a unit's size FUN_00620510 and the MeleeRng
FUN_00622870.
"""
import sys

from emu import Emu
from player_reach import lines_of

BUILD, RESOLVE = 0x5A5490, 0x57D4F0
TABLES = 0x744304                 # +0xa78 MonStats / +0xa80 count
RECORD = 0x1A8
W = H = 64
MERC_ID, UNIT_ID, MERC_CLASS, MONSTER_CLASS = 1, 500, 0x152, 0x10
MUTATIONS = (                     # (patches, what they do)
    (((0x57D58B, b"\x90\x90\x90\x90\x90\x90"),), "FUN_0057d4f0 ignores its reach test (the blow always lands)"),
    (((0x57D57D, b"\xb1\x01\x90\x90"),), "FUN_0057d4f0 asks with extra 1 (a player's) for the monster"),
    (((0x622CAC, b"\x8d\x5c\x10\x02"),), "FUN_00622c40's reach one wider (range + extra + 2)"),
    (((0x622CD2, b"\x68\x00\x00\x00\x00"),), "the line test's mask 0 (no wall cuts it)"),
)


class Rig:
    """A mercenary, one monster in one room over a collision grid, and its action's blow, patched if asked."""

    def __init__(self, patches=()):
        """Load game.exe, apply the patches, build the units and tables and hook the callees."""
        self.e = e = Emu()
        for at, data in patches:
            e.mu.mem_write(at, data)
            e.mu.ctl_remove_cache(at, at + len(data))
        if not patches and (e.read(0x5A54BA, 14) != b"\x6a\x00\x6a\x00\x53\x8b\xd7\x8b\xce\xe8\x48\x97\xfd\xff"
                            or e.read(0x57D57D, 12) != b"\x8d\x4c\x09\x01\x51\x56\x53\xe8\xb7\x56\x0a\x00"):
            raise SystemExit("merc_hit_reach: FUN_005a5490's roll or FUN_0057d4f0's reach isn't where expected in this game.exe")
        rows = 0x300
        table = e.alloc(0xC00)
        monstats = e.alloc(rows * RECORD)
        e.w32(TABLES, table)
        e.w32(table + 0xA78, monstats)
        e.w32(table + 0xA80, rows)
        for row in range(rows):
            e.w32(monstats + row * RECORD, row << 16)
        self.words = e.alloc(W * H * 2)
        coll = e.alloc(0x40)
        e.w32(coll + 8, W)
        e.w32(coll + 0x20, self.words)
        self.room = e.alloc(0x100)
        e.w32(self.room + 0x20, coll)
        for off, value in ((0x4C, 0), (0x50, 0), (0x54, W), (0x58, H)):
            e.w32(self.room + off, value)
        self.game = e.alloc(0x100)
        self.merc, self.unit = e.alloc(0x200), e.alloc(0x200)
        self.merc_path, self.unit_path = e.alloc(0x100), e.alloc(0x100)
        e.w32(self.merc, 1)                              # a monster: the hireling
        e.w32(self.merc + 4, MERC_CLASS)
        e.w32(self.merc + 0xC, MERC_ID)
        e.w32(self.merc + 0x10, 4)                       # A1
        e.w32(self.unit, 1)                              # a monster, not a tentacle or a vulture
        e.w32(self.unit + 4, MONSTER_CLASS)
        e.w32(self.unit + 0xC, UNIT_ID)
        e.w32(self.unit + 0x10, 1)
        for unit, path in ((self.merc, self.merc_path), (self.unit, self.unit_path)):
            e.w32(unit + 0x2C, path)
        self.node = e.alloc(0x100)
        self.cur = {"size": 2, "range": 0, "landed": [], "dropped": 0}
        cur = self.cur

        def build_record(engine):
            """FUN_0057dbf0(game, merc; unit, &record, flag): the record on the mercenary's list, keyed as FUN_0057d4f0 reads it."""
            target = engine.arg(0)
            engine.w32(self.node + 4, engine.r32(self.merc))
            engine.w32(self.node + 8, engine.r32(self.merc + 0xC))
            engine.w32(self.node + 0xC, engine.r32(target))
            engine.w32(self.node + 0x10, engine.r32(target + 0xC))
            engine.mu.mem_write(self.node + 0x14, engine.read(engine.arg(1), 0x70))
            engine.w32(self.node + 0x84, 0)
            engine.w32(self.merc + 0xAC, self.node)
            return 0

        def memset(engine):
            """FUN_00681ef0 (cdecl memset)."""
            engine.mu.mem_write(engine.arg(0), bytes([engine.arg(1) & 0xFF]) * engine.arg(2))
            return engine.arg(0)

        def landed(engine):
            cur["landed"].append(engine.arg(0))
            return 0

        def dropped(engine):
            cur["dropped"] += 1
            engine.w32(self.merc + 0xAC, 0)
            return 0

        e.hook(0x553540, lambda _e: self.unit, 2)
        e.hook(0x681EF0, memset, 0)
        e.hook(0x554200, lambda _e: 1, 1)
        e.hook(0x5A4EE0, lambda _e: 1, 0)
        e.hook(0x57D9B0, lambda _e: 1, 2)
        e.hook(0x57DFB0, lambda _e: 0, 3)
        e.hook(0x639DF0, lambda _e: 0, 2)
        e.hook(0x57DBF0, build_record, 3)
        e.hook(0x57C6C0, lambda _e: 0, 3)
        e.hook(0x621E40, lambda _e: 0, 3)
        e.hook(0x623C20, lambda _e: 0, 0)
        e.hook(0x57D3D0, lambda _e: 0, 2)
        e.hook(0x5C0C30, lambda _e: 0, 3)
        e.hook(0x5D10C0, lambda _e: 0, 2)
        e.hook(0x57CEE0, landed, 2)
        e.hook(0x57C9F0, dropped, 1)
        e.hook(0x620BB0, lambda _e: self.room, 1)
        e.hook(0x620510, lambda engine: 2 if engine.arg(0) == self.merc else cur["size"], 1)
        e.hook(0x622870, lambda _e: cur["range"], 1)

    def run(self, fields):
        """1 when the blow reaches the monster (FUN_0057cee0 on it), else 0."""
        e, cur = self.e, self.cur
        px, py, mx, my, size, _walk, reach, walls = fields[:8]
        grid = bytearray(W * H * 2)
        for k in range(walls):
            x, y, word = fields[8 + 3 * k:11 + 3 * k]
            grid[(y * W + x) * 2:(y * W + x) * 2 + 2] = word.to_bytes(2, "little")
        e.mu.mem_write(self.words, bytes(grid))
        for path, x, y in ((self.merc_path, px, py), (self.unit_path, mx, my)):
            e.w32(path, (x << 16) | 0x8000)
            e.w32(path + 4, (y << 16) | 0x8000)
        e.w32(self.merc + 0xAC, 0)
        cur.update(size=size, range=reach, landed=[], dropped=0)
        e.call(BUILD, ecx=self.merc, edx=self.game, require_return=True)    # FUN_005a7670 0x5a7777..0x5a777b
        if e.r32(self.merc + 0xAC) != self.node:
            raise RuntimeError("FUN_005a5490 built no record")
        e.call(RESOLVE, self.unit, 0, ecx=self.game, edx=self.merc, require_return=True)   # 0x5a778b..0x5a7792
        if any(unit != self.unit for unit in cur["landed"]) or len(cur["landed"]) > 1 or cur["dropped"] != 1:
            raise RuntimeError(f"landed {cur['landed']}, dropped {cur['dropped']}")
        return int(bool(cur["landed"]))


def parse(line):
    """A case line's numbers, in the 64 x 64 grid; None for a blank line, exit on a malformed one."""
    words = line.split()
    if not words:
        return None
    try:
        fields = [int(word) for word in words]
    except ValueError:
        sys.exit(f"bad case: {line.strip()}")
    if len(fields) < 9 or len(fields) != 9 + 3 * fields[8] or not all(0 <= value < W for value in fields[1:5] + fields[9::3] + fields[10::3]):
        sys.exit(f"bad case: {line.strip()}")
    return fields


def game(path, patches=()):
    """Each case with 1 when game.exe's blow lands on the monster; the answers as a list."""
    rig, answers = Rig(patches), []
    for line in lines_of(path):
        fields = parse(line)
        if fields is None:
            continue
        answers.append((fields[0], rig.run(fields[1:])))
    return answers


def mutation_check(path):
    """game.exe on the cases, then each mutant, which must answer some case differently."""
    stock = game(path)
    if not stock or not any(hit for _, hit in stock) or all(hit for _, hit in stock):
        sys.exit(f"mismatch: {len(stock)} cases, none or all struck")
    print(f"ok: {len(stock)} cases, {sum(hit for _, hit in stock)} struck")
    for patches, what in MUTATIONS:
        try:
            caught = game(path, patches) != stock
        except RuntimeError:
            caught = True
        if not caught:
            sys.exit(f"not caught: {what}")
        print(f"caught: {what}")


USAGE = "usage: merc_hit_reach.py game CASES | --mutation-check CASES"


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "game":
        for case_id, hit in game(args[1]):
            print(case_id, hit)
    elif len(args) == 2 and args[0] == "--mutation-check":
        mutation_check(args[1])
    else:
        sys.exit(USAGE)
