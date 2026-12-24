# SPDX-License-Identifier: GPL-3.0-or-later
"""The Storm shrine's life loss in game.exe as the oracle: Arg0 % of a unit's whole points of life.

    set -o pipefail   # a failed step stops the chain: no compare of partial outputs
    uv run python storm_shrine.py gen 100000 1 > cases.txt &&     # `type life pct`
    uv run python storm_shrine.py game < cases.txt > game.txt &&   # each case and `| life'`
    ../../build/tests/test_storm_shrine --storm-shrine < cases.txt | grep ' | ' > d2d.txt &&
    uv run python storm_shrine.py compare game.txt d2d.txt         # `N cases, M differ`; exit 1 on a difference or a bad input
    inc=../../tests/storm_shrine_cases.inc   # the tracked file replaced only on success
    uv run python storm_shrine.py inc 2000 1 > "$inc.tmp" && mv "$inc.tmp" "$inc" || rm -f "$inc.tmp"

A case: the struck unit's type (0 a player, 1 a monster: the merc is one too), its life (stat 6, 256ths) and the
shrine's Arg0 (`pct`, its row's +4: Shrines.txt has 50). FUN_00582da0 (ECX the shrine's context {game, the shrine
object, the player who used it}, EDX its row) runs for real: the unit search (FUN_0065a950 / FUN_0065ac70, hooked)
hands it the one unit; a type 0 or 1 unit that FUN_005541b0 (hooked: 0, it stands) passes loses, by FUN_006272b0
(hooked, its stat 6 add recorded), -((stat 6 >> 8) x Arg0 / 100) << 8 (0x582ea2..0x582ed1: SAR, IMUL, the signed
/ 100 toward zero): Arg0 % of the floor of its whole points, its fraction of a point kept. Each line prints the
life after (the life when nothing was added).
Hooked (inputs and side effects, not the claim): the shrine's room FUN_00620bb0, the search FUN_0065a950 /
FUN_0065ac70 / FUN_0065aa00, the stand test FUN_005541b0, the stats FUN_00625480 (the unit's stat 6, the player's
level 0xc for the fireballs), the stat add FUN_006272b0 and the fireballs' missile FUN_0059fa30.
d2d's side: storm_life (world/internal.hpp, objects.cpp's Storm) on the player's life stat or on a Monster made
with that life (Monster::set_life_fine), its life after (Monster::life_fine).
"""
import random
import re
import sys

USAGE = "usage: storm_shrine.py gen N SEED | game < CASES | compare GAME D2D | inc N SEED"
FIELDS = 3
LIFE, PCT = (0, 0x7FFFFFFF), (0, 100)   # stat 6 is a 32-bit signed value; pct <= 100 keeps pct x whole and the loss << 8 in 32 bits
STORM, STAT_ADD, STAT_GET = 0x582DA0, 0x6272B0, 0x625480


def integer(field):
    """A decimal field as test_storm_shrine's `>>` reads it: an optional sign and digits (no `_`, no spaces)."""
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
    return emu.Emu()                             # no table is read: the CRT's memset alone runs


class Rig:
    def __init__(self, e):
        self.e = e
        self.game, self.ctx, self.row = e.alloc(0x100), e.alloc(0x20), e.alloc(0x20)
        self.shrine, self.path, self.player, self.unit = (e.alloc(0x100) for _ in range(4))
        self.array = e.alloc(0x10)
        e.w32(self.ctx, self.game)
        e.w32(self.ctx + 4, self.shrine)
        e.w32(self.ctx + 8, self.player)
        e.w32(self.shrine, 2)                    # an object: its place is its static path's +0xc / +0x10
        e.w32(self.shrine + 0x2C, self.path)
        e.w32(self.path + 0xC, 5000)
        e.w32(self.path + 0x10, 5000)
        e.w32(self.row + 8, 2000)                # Arg1, the search's reach (the hooked search ignores it)
        e.w32(self.array, self.unit)
        self.life, self.added = 0, []
        hooks = ((0x620BB0, lambda e: 0x1000, 1), (0x65A950, self.search, 8), (0x65AC70, lambda e: 0, 1),
                 (0x65AA00, lambda e: 0, 1), (0x5541B0, lambda e: 0, 0), (STAT_GET, self.stat, 3),
                 (STAT_ADD, self.add, 4), (0x59FA30, lambda e: 0, 0))
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def search(self, e):
        found = e.arg(1)                         # the search's record: its unit array (+4) and count (+0x18)
        e.w32(found + 4, self.array)
        e.w32(found + 0x18, 1)
        return 0

    def stat(self, e):
        unit, index = e.arg(0), e.arg(1)
        if unit == self.unit and index == 6:
            return self.life & 0xFFFFFFFF
        if unit == self.player and index == 0xC:
            return 30
        raise AssertionError(f"stat {index:#x} of {unit:#x}")

    def add(self, e):
        self.added.append((e.arg(0), e.arg(1), signed(e.arg(2)), e.arg(3)))
        return 0

    def run(self, kind, life, pct):
        e = self.e
        e.w32(self.unit, kind)
        e.w32(self.row + 4, pct)
        self.life, self.added = life, []
        e.call(STORM, ecx=self.ctx, edx=self.row, limit=500000)
        after = life
        for unit, index, value, last in self.added:
            if (unit, index, last) != (self.unit, 6, 0):
                raise AssertionError(f"an add off the case's life: {unit:#x} {index} {value} {last}")
            after += value
        return after


def gen(count, seed):
    rng = random.Random(seed)
    for kind in (0, 1):                          # the edges: under a point, a point's ends, the fraction's ends
        for life in (0, 1, 255, 256, 257, 511, 512, 767, 768, 0x100 * 101 - 1, LIFE[1]):
            for pct in (0, 1, 50, 99, 100):
                print(kind, life, pct)
    for _ in range(count):
        whole = rng.choice((rng.randint(0, 20), rng.randint(0, 2000), rng.randint(0, 200000), rng.randint(0, LIFE[1] >> 8)))
        life = min(whole * 256 + rng.choice((0, rng.randint(0, 255), 255, 1)), LIFE[1])
        pct = rng.choice((50, 50, rng.randint(*PCT)))
        print(rng.randint(0, 1), life, pct)


def parse(line):
    field = line.split()
    if len(field) != FIELDS or not all(integer(f) for f in field):
        sys.exit(f"bad case: {line.strip()!r}")
    kind, life, pct = (int(f) for f in field)
    if kind not in (0, 1) or not LIFE[0] <= life <= LIFE[1] or not PCT[0] <= pct <= PCT[1]:
        sys.exit(f"case out of range: {line.strip()!r}")
    return kind, life, pct


def cases(lines):
    rig = Rig(boot())
    for line in lines:
        if not line.strip():
            continue
        kind, life, pct = parse(line)
        yield kind, life, pct, rig.run(kind, life, pct)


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
            if len(case) != FIELDS or len(result) != 1 or not all(integer(f) for f in case + result):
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


def inc(count, seed):
    rng = random.Random(f"storm inc {seed}")
    lines = []
    for kind in (0, 1):
        for life in (0, 1, 255, 256, 257, 511, 512, 767, 768, LIFE[1]):
            for pct in (0, 1, 50, 99, 100):
                lines.append(f"{kind} {life} {pct}")
    while len(lines) < count:
        whole = rng.choice((rng.randint(0, 20), rng.randint(0, 2000), rng.randint(0, 200000)))
        lines.append(f"{rng.randint(0, 1)} {whole * 256 + rng.choice((0, rng.randint(1, 255)))} {rng.choice((50, rng.randint(*PCT)))}")
    print("// Stock game.exe 1.14d: the Storm shrine's life loss on a unit (FUN_00582da0, 0x582ea2..0x582ed1);")
    print(f"// generated by tools/emu/storm_shrine.py inc {count} {seed}.")
    print("// type (0 player, 1 monster) life pct | its life after")
    print("struct StormShrineCase { int type, life, pct, after; };")
    print("constexpr StormShrineCase kStormShrineCases[] = {")
    for kind, life, pct, after in cases(lines):
        print(f"    {{ {kind}, {life}, {pct}, {after} }},")
    print("};")


def main():
    a = sys.argv[1:]
    if not a or (a[0], len(a)) not in {("gen", 3), ("game", 1), ("compare", 3), ("inc", 3)}:
        sys.exit(USAGE)
    if a[0] in ("gen", "inc") and not all(integer(f) for f in a[1:]):
        sys.exit(USAGE)
    if a[0] == "gen":
        gen(int(a[1]), int(a[2]))
    elif a[0] == "game":
        for kind, life, pct, after in cases(sys.stdin):
            print(kind, life, pct, "|", after)
    elif a[0] == "inc":
        inc(int(a[1]), int(a[2]))
    else:
        compare(a[1], a[2])


if __name__ == "__main__":
    main()
