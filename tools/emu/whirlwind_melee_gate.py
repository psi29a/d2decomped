# SPDX-License-Identifier: GPL-3.0-or-later
"""Does Whirlwind's pass strike the unit it found? game.exe 1.14d's do 76 (FUN_005d9580) on a wall map.

The d2d side is tests/game/test_player_reach.cpp (`--whirl-hit`: the real Fight::move_event). The cases are
tools/emu/player_reach.py's (`id px py mx my msize mwalk range nwalls x y word ...`, subtiles; the whirler at
(px, py), one monster of MonStats2 SizeX `msize` at (mx, my), the weapon's rangeadder `range`, the wall
subtiles and their collision words).

    python3 player_reach.py gen N SEED > cases.tsv
    python3 whirlwind_melee_gate.py game cases.tsv > game.tsv   # `id 1`: the pass's blow reaches the monster
    test_player_reach --whirl-hit cases.tsv | grep -E '^[0-9]+ -?[0-9]+$' > d2d.tsv
    python3 player_reach.py compare game.tsv d2d.tsv            # `N cases, M differ`
    python3 whirlwind_melee_gate.py --mutation-check cases.tsv   # 4 mutants caught

Do 76, on one strike (FUN_005d9320 answers 1), finds the unit with FUN_0056bd10 (0x5d969f: whole subtiles
within 5, tools/emu/whirlwind_reach.py), then rolls with FUN_0057ec10(whirler, unit, hit class, 0) (0x5d96ee:
the `push 0` at 0x5d96dd stays on the stack, FUN_006449f0 pops 3) and builds the record (FUN_0057dbf0,
0x5d9774). FUN_0057d4f0(whirler, unit, 0) (0x5d9781) then finds that record and asks
FUN_00622c40(whirler, unit, extra) again (0x57d584), `extra` 1 for a player whirler (3 for a monster,
0x57d577..0x57d57d). Out of reach it drops the record (FUN_0057c9f0 at 0x57d678) and nothing lands: no event 7
or 3, no damage (FUN_0057cee0). The line printed: `id 1` when FUN_0057d4f0 reaches FUN_0057cee0 with the
monster, `id 0` when it doesn't or the pick found none.

What runs for real: FUN_005d9580, FUN_0056bd10 with its callback 0x56bcd0 and walk FUN_0056b7e0 (and their
getters), FUN_0057ec10, FUN_0057d4f0, FUN_00622c40, FUN_00463860 (a small MonStats table), FUN_00641530 (the
unit distance), FUN_00622aa0 -> FUN_00622920 -> FUN_0064e260 (the line over the room's collision words, mask
0x804). Hooked (inputs and side effects, not the claim): the skill and its rows (FUN_006439f0, FUN_006444a0,
FUN_006444d0, FUN_006446a0 / FUN_00644660 the node's flags, FUN_00644500 the last id -1, FUN_006445e0),
FUN_005541b0 (0), FUN_00553dc0, FUN_005d9320 (one strike), FUN_006449f0 (the hit class), FUN_0057ec10's rolls
(FUN_00554200 a foe, FUN_005a4ee0 may be struck, FUN_0057d9b0 the to-hit passes, FUN_0057dfb0 no block,
FUN_00639df0 0), FUN_00646ca0 / FUN_0056e0c0, FUN_0057dbf0 (puts the record on the whirler's list at +0xac, as
FUN_0057d4f0's search reads it), what FUN_0057d4f0 does on the land path (FUN_0057c6c0, FUN_00621e40,
FUN_00623c20, FUN_0057d3d0, FUN_005c0c30, FUN_005d10c0, FUN_0057cee0, FUN_0057c9f0), the walk's rooms
(FUN_00620bb0 the one room, FUN_00619790, FUN_0061ab00, FUN_0056b770) and its aurafilter (FUN_0056b3e0 1,
FUN_00457490 0), a unit's size FUN_00620510 and the weapon's range FUN_00622870.
"""
import sys

from emu import Emu
from player_reach import lines_of

DO, SKILL_ID, SKILL_LEVEL = 0x5D9580, 5, 10
TABLES = 0x744304                 # +0xa78 MonStats / +0xa80 count, +0xb98 Skills / +0xba0 count
RECORD, SKILL_ROW = 0x1A8, 0x23C
W = H = 64
WHIRLER_ID, UNIT_ID, MONSTER_CLASS = 1, 500, 0x10
MUTATIONS = (                     # (patches, what they do)
    (((0x57D58B, b"\x90\x90\x90\x90\x90\x90"),), "FUN_0057d4f0 ignores its reach test (the blow always lands)"),
    (((0x57D57D, b"\xb1\x03\x90\x90"),), "FUN_0057d4f0 asks with extra 3 (a monster's) for the player"),
    (((0x622CAC, b"\x8d\x5c\x10\x02"),), "FUN_00622c40's reach one wider (range + extra + 2)"),
    (((0x622CD2, b"\x68\x00\x00\x00\x00"),), "the line test's mask 0 (no wall cuts it)"),
)


class Rig:
    """A whirler, one monster in one room over a collision grid, and do 76, patched if asked."""

    def __init__(self, patches=()):
        """Load game.exe, apply the patches, build the units and tables and hook the callees."""
        self.e = e = Emu()
        for at, data in patches:
            e.mu.mem_write(at, data)
            e.mu.ctl_remove_cache(at, at + len(data))
        if not patches and (e.read(0x5D96DD, 2) != b"\x6a\x00" or e.read(0x5D977C, 10) != b"\x6a\x00\x57\x8b\xd6\xe8\x6a\x3d\xfa\xff"
                            or e.read(0x57D57D, 12) != b"\x8d\x4c\x09\x01\x51\x56\x53\xe8\xb7\x56\x0a\x00"):
            raise SystemExit("whirlwind_melee_gate: do 76's calls or FUN_0057d4f0's reach aren't where expected in this game.exe")
        rows = 0x300
        table = e.alloc(0xC00)
        monstats, skills = e.alloc(rows * RECORD), e.alloc((SKILL_ID + 1) * SKILL_ROW)
        e.w32(TABLES, table)
        e.w32(table + 0xA78, monstats)
        e.w32(table + 0xA80, rows)
        e.w32(table + 0xB98, skills)
        e.w32(table + 0xBA0, SKILL_ID + 1)
        for row in range(rows):
            e.w32(monstats + row * RECORD, row << 16)
        self.words = e.alloc(W * H * 2)
        coll = e.alloc(0x40)
        e.w32(coll + 8, W)
        e.w32(coll + 0x20, self.words)
        self.room, self.rooms = e.alloc(0x100), e.alloc(4)
        e.w32(self.room + 0x20, coll)
        for off, value in ((0x4C, 0), (0x50, 0), (0x54, W), (0x58, H)):
            e.w32(self.room + off, value)
        e.w32(self.rooms, self.room)
        self.game = e.alloc(0x100)
        self.whirler, self.unit = e.alloc(0x200), e.alloc(0x200)
        self.whirler_path, self.unit_path = e.alloc(0x100), e.alloc(0x100)
        e.w32(self.whirler, 0)                           # a player
        e.w32(self.whirler + 0xC, WHIRLER_ID)
        e.w32(self.whirler + 0x10, 0x12)                 # a mode other than dead (0x57d5a8)
        e.w32(self.unit, 1)                              # a monster, not a tentacle or a vulture
        e.w32(self.unit + 4, MONSTER_CLASS)
        e.w32(self.unit + 0xC, UNIT_ID)
        e.w32(self.unit + 0x10, 1)
        for unit, path in ((self.whirler, self.whirler_path), (self.unit, self.unit_path)):
            e.w32(unit + 0x2C, path)
        e.w32(self.room + 0x74, self.unit)               # the room's one unit; its +0xe8 (next) stays 0
        self.node = e.alloc(0x100)
        self.cur = {"size": 2, "range": 0, "flags": 1, "landed": [], "dropped": 0}
        cur = self.cur

        def room_list(engine):
            """FUN_00619790(room, &list, &count): the one room."""
            engine.w32(engine.arg(1), self.rooms)
            engine.w32(engine.arg(2), 1)
            return 0

        def build_record(engine):
            """FUN_0057dbf0(game, whirler; unit, &record, flag): the record on the whirler's list, keyed as FUN_0057d4f0 reads it."""
            target = engine.arg(0)
            engine.w32(self.node + 4, engine.r32(self.whirler))
            engine.w32(self.node + 8, engine.r32(self.whirler + 0xC))
            engine.w32(self.node + 0xC, engine.r32(target))
            engine.w32(self.node + 0x10, engine.r32(target + 0xC))
            engine.mu.mem_write(self.node + 0x14, engine.read(engine.arg(1), 0x70))
            engine.w32(self.node + 0x84, 0)
            engine.w32(self.whirler + 0xAC, self.node)
            return 0

        def memset(engine):
            """FUN_00681ef0 (cdecl memset)."""
            engine.mu.mem_write(engine.arg(0), bytes([engine.arg(1) & 0xFF]) * engine.arg(2))
            return engine.arg(0)

        def set_flags(engine):
            cur["flags"] = engine.arg(1)
            return 0

        def landed(engine):
            cur["landed"].append(engine.arg(0))
            return 0

        def dropped(engine):
            cur["dropped"] += 1
            engine.w32(self.whirler + 0xAC, 0)
            return 0

        skill_node = e.alloc(0x40)
        e.hook(0x6439F0, lambda _e: skill_node, 0)
        e.hook(0x6444A0, lambda _e: 1, 1)
        e.hook(0x6444D0, lambda _e: 1, 1)
        e.hook(0x6446A0, lambda _e: cur["flags"], 1)
        e.hook(0x644660, set_flags, 2)
        e.hook(0x644500, lambda _e: 0xFFFFFFFF, 1)
        e.hook(0x6445E0, lambda _e: 0, 2)
        e.hook(0x5541B0, lambda _e: 0, 0)
        e.hook(0x553DC0, lambda _e: 0, 1)
        e.hook(0x5D9320, lambda _e: 1, 2)
        e.hook(0x681EF0, memset, 0)
        e.hook(0x6449F0, lambda _e: 0, 3)
        e.hook(0x554200, lambda _e: 1, 1)
        e.hook(0x5A4EE0, lambda _e: 1, 0)
        e.hook(0x57D9B0, lambda _e: 1, 2)
        e.hook(0x57DFB0, lambda _e: 0, 3)
        e.hook(0x639DF0, lambda _e: 0, 2)
        e.hook(0x646CA0, lambda _e: 0, 4)
        e.hook(0x56E0C0, lambda _e: 0, 2)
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
        e.hook(0x619790, room_list, 3)
        e.hook(0x61AB00, lambda _e: 0, 1)
        e.hook(0x56B770, lambda _e: 1, 0)
        e.hook(0x56B3E0, lambda _e: 1, 1)
        e.hook(0x457490, lambda _e: 0, 0)
        e.hook(0x620510, lambda engine: 2 if engine.arg(0) == self.whirler else cur["size"], 1)
        e.hook(0x622870, lambda _e: cur["range"], 1)

    def run(self, fields):
        """1 when the pass's blow reaches the monster (FUN_0057cee0 on it), else 0."""
        e, cur = self.e, self.cur
        px, py, mx, my, size, _walk, reach, walls = fields[:8]
        grid = bytearray(W * H * 2)
        for k in range(walls):
            x, y, word = fields[8 + 3 * k:11 + 3 * k]
            grid[(y * W + x) * 2:(y * W + x) * 2 + 2] = word.to_bytes(2, "little")
        e.mu.mem_write(self.words, bytes(grid))
        for path, x, y in ((self.whirler_path, px, py), (self.unit_path, mx, my)):
            e.w32(path, (x << 16) | 0x8000)
            e.w32(path + 4, (y << 16) | 0x8000)
        e.w32(self.whirler + 0xAC, 0)
        cur.update(size=size, range=reach, flags=1, landed=[], dropped=0)
        done = e.call(DO, SKILL_ID, SKILL_LEVEL, ecx=self.game, edx=self.whirler, require_return=True)
        if done != 1 or any(unit != self.unit for unit in cur["landed"]) or len(cur["landed"]) > 1 or cur["dropped"] > 1:
            raise RuntimeError(f"do 76 answered {done}, landed {cur['landed']}, dropped {cur['dropped']}")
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
    """Each case with 1 when game.exe's pass strikes the monster; the answers as a list."""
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


USAGE = "usage: whirlwind_melee_gate.py game CASES | --mutation-check CASES"


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "game":
        for case_id, hit in game(args[1]):
            print(case_id, hit)
    elif len(args) == 2 and args[0] == "--mutation-check":
        mutation_check(args[1])
    else:
        sys.exit(USAGE)
