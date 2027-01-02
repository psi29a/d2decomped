# SPDX-License-Identifier: GPL-3.0-or-later
"""Where does a pet's walk at its foe end? game.exe 1.14d's chase check FUN_006503f0 on a pet's path.

The d2d side is tests/game/test_pet_walk_end.cpp (`--walk-end`: the real Fight::pets_turn with the pet on a walk
at its foe, the Raven's think or with `--necro` NecroPet's, and whether that walk goes on this frame). The cases
are player_reach.py's line format (`id px py mx my msize mwalk range nwalls x y word ...`, subtiles): the pet at
(px, py), its foe at (mx, my) of SizeX `msize`, `range` the pet's MonStats2 MeleeRng, then the wall subtiles and
their collision words; `mwalk` isn't read. `gen` makes them with missile walls only (word 4: in the think's line
mask 0x804, not in a walker's 0x3c01), so no wall stops the pet's step and a walk's end is the check's.
`--pet-size N` is the pet's SizeX (0 when not given: the Raven's; NecroPet's takes 2), `--player` makes the foe a
player (size 2), `--tentacle` a Tentacle Head (class 0x105); `--necro` is read by the d2d side only.

    python3 pet_walk_end.py gen N SEED > cases.tsv
    python3 pet_walk_end.py game cases.tsv --pet-size 0 > game.tsv          # `id 1`: the walk goes on
    test_pet_walk_end --walk-end cases.tsv --pet-size 0 | grep -E '^[0-9]+ [0-9]$' > d2d.tsv
    python3 pet_think_melee.py compare game.tsv d2d.tsv                     # `N cases, M differ`
    python3 pet_walk_end.py --mutation-check cases.tsv                      # 3 mutants caught

A pet's think walks at a unit through FUN_005deb60: the Raven 0x5ece0f and the Cycle of Life 0x5ecb42 by
FUN_005dec80 (mode 2), the Spirit Wolf 0x5ed219, Fenris 0x5ed639 / 0x5ed6b8, the ShadowWarrior 0x5eb369 and the
ShadowMaster 0x5ebea3 by FUN_005ded20 (mode 0xf), NecroPet 0x5e4a90 by FUN_005ded40 (mode 2), the ShadowMaster
0x5ebbf6 by FUN_005ded00 (mode 0xf). Each passes 1 as FUN_005deb60's fifth word, which goes to FUN_00649070(path,
1) at 0x5deb98: the path's stop distance +0x93 = 1 - 1 = 0 (0x649087). The Grizzly's FUN_005deca0 (0x5ed996) calls
FUN_00649070(path, 1) itself (0x5decb2). FUN_005a7c20 makes the unit the path's target (FUN_00648b90, 0x5a7ce4).
The walk queues no think of its own: the driver FUN_005b1740 queues none, the Raven's walk branch none
(0x5ece0a..0x5ece1a), and FUN_005deb60 skips its flag bits when the walk starts (0x5debcc..0x5debd0: FUN_005a7c20's
result non-zero jumps to 0x5dec67), so NecroPet's flags 7 act only on a walk that fails to start. Each frame of the walk FUN_00650840
runs FUN_006503f0 first: with a target, 0 (over) when FUN_00641530(target, unit) <= +0x93 (0x650452..0x650460),
else a re-path when the target moved over 5 subtiles from the path's SP2, else on (tools/emu/moves.py checks it
against rules::chase_check). This runs it on a pet's path: `id 0` over, `id 1` on (SP2 is the foe's spot and the
path is one point in of three, so no re-path comes up).

What runs for real: FUN_00649070 (the stop byte), FUN_006503f0 and its FUN_00641530 (the distance) and
FUN_00679250 (the target's spot). Hooked, as tools/emu/pet_hit_reach.py's rig: a unit's room FUN_00620bb0 and
its size FUN_00620510 (the MeleeRng FUN_00622870 is hooked too, unread here); the re-path FUN_00650350 must not
be called.
"""
import random
import sys

from pet_hit_reach import parse
from pet_think_melee import ThinkRig
from player_reach import lines_of

CHECK, STOP = 0x6503F0, 0x649070
MISSILE = 4                       # a collision word in the think's line mask 0x804 and in no walker's 0x3c01
MUTATIONS = (                     # (patches, what they do)
    (((0x650460, b"\x7d"),), "FUN_006503f0 stops only under the stop distance (0x650460 jg -> jge)"),
    (((0x650460, b"\xeb"),), "FUN_006503f0 never stops at its target (0x650460 jg -> jmp)"),
    (((0x649087, b"\x90\x90"),), "FUN_00649070 keeps its word as the stop (0x649087 sub al, 1 dropped: stop 1)"),
)


class WalkRig(ThinkRig):
    """pet_think_melee's pet and foe; the pet's path a walk at the foe."""

    def __init__(self, patches=(), pet_size=0, player=False, tentacle=False):
        """Load game.exe, patch it, build the units; the re-path is an error."""
        super().__init__(patches, pet_size, player, tentacle)
        e = self.e
        if not patches and (e.read(0x650450, 0x12) != bytes.fromhex("5350e8d910ffff0fb696930000003bc27f07")
                            or e.read(0x649087, 2) != b"\x2c\x01"):
            raise SystemExit("pet_walk_end: FUN_006503f0's stop test or FUN_00649070 isn't where expected in this game.exe")

        def repath(_engine):
            raise RuntimeError("FUN_006503f0 asked for a re-path")
        e.hook(0x650350, repath, 2)

    def goes_on(self, fields):
        """1 when FUN_006503f0 lets the pet's walk at its foe go on this frame, 0 when it's over."""
        e, cur = self.e, self.cur
        px, py, mx, my, size, _walk, reach = fields[:7]
        for path, x, y in ((self.pet_path, px, py), (self.foe_path, mx, my)):
            e.w32(path, (x << 16) | 0x8000)
            e.w32(path + 4, (y << 16) | 0x8000)
        cur.update(size=size, range=reach)
        path = self.pet_path
        e.mu.mem_write(path + 0x93, b"\xff")
        e.call(STOP, path, 1, require_return=True)              # 0x5deb98: FUN_00649070(path, 1)
        e.w32(path + 0x58, self.foe)                             # the target (FUN_00648b90)
        e.w32(path + 0x3C, 2)                                    # a walk's type (FUN_006503f0 sets apart only 5 / 6)
        spot = (my << 16) | mx
        e.w32(path + 0x14, spot)                                 # SP2: the foe where it stood when pathed
        e.w32(path + 0x18, spot)                                 # SP3
        e.w32(path + 0x24, 1)                                    # one point in ...
        e.w32(path + 0x28, 3)                                    # ... of three
        e.mu.mem_write(path + 0x94, b"\x14")                     # the re-path budget (FUN_006490e0(path, 0x14))
        got = e.call(CHECK, regs={"esi": path}, require_return=True)
        if got not in (0, 1):
            raise RuntimeError(f"FUN_006503f0 returned {got}")
        return got


def gen(n, seed):
    """Cases: every offset within 10 with each size and MeleeRng, no walls; then `n` random ones with missile walls."""
    rng, out = random.Random(seed), []
    for dx in range(-10, 11):
        for dy in range(-10, 11):
            for size in (1, 2, 3):
                for reach in (0, 1, 2, 3):
                    out.append(f"{len(out)} 30 30 {30 + dx} {30 + dy} {size} 0 {reach} 0")
    for _ in range(n):
        px, py = rng.randrange(20, 40), rng.randrange(20, 40)
        mx, my = px + rng.randrange(-9, 10), py + rng.randrange(-9, 10)
        size, reach = rng.choice((1, 2, 2, 3)), rng.choice((0, 0, 1, 2, 3))
        cx, cy = (px + mx) // 2 + rng.randrange(-1, 2), (py + my) // 2 + rng.randrange(-1, 2)
        walls = list(dict.fromkeys((cx + rng.randrange(-1, 2), cy + rng.randrange(-1, 2)) for _ in range(rng.choice((0, 1, 2, 4)))))
        cells = "".join(f" {x} {y} {MISSILE}" for x, y in walls)
        out.append(f"{len(out)} {px} {py} {mx} {my} {size} 0 {reach} {len(walls)}{cells}")
    print("\n".join(out))


def game(path, patches=(), pet_size=0, player=False, tentacle=False):
    """Each case's answer (1 the walk goes on, 0 it's over) as a list of (id, answer)."""
    rig, answers = WalkRig(patches, pet_size, player, tentacle), []
    for line in lines_of(path):
        fields = parse(line)
        if fields is None:
            continue
        answers.append((fields[0], rig.goes_on(fields[1:])))
    return answers


def mutation_check(path, **way):
    """game.exe on the cases, then each mutant, which must answer some case differently."""
    stock = game(path, (), **way)
    over = sum(answer == 0 for _, answer in stock)
    if not stock or over == 0 or over == len(stock):
        sys.exit(f"mismatch: {len(stock)} cases, {over} over")
    print(f"ok: {len(stock)} cases, {over} over")
    for patches, what in MUTATIONS:
        if game(path, patches, **way) == stock:
            sys.exit(f"not caught: {what}")
        print(f"caught: {what}")


USAGE = ("usage: pet_walk_end.py gen N SEED | (game | --mutation-check) CASES [--pet-size N] [--player] [--tentacle]"
         " [--necro]")


def options(words):
    """The way a case runs, from the words after CASES (`--necro` is the d2d side's and changes nothing here)."""
    way, k = {"pet_size": 0, "player": False, "tentacle": False}, 0
    while k < len(words):
        if words[k] in ("--player", "--tentacle"):
            way[words[k][2:]] = True
            k += 1
        elif words[k] == "--necro":
            k += 1
        elif words[k] == "--pet-size" and k + 1 < len(words) and words[k + 1].isdigit() and int(words[k + 1]) <= 3:
            way["pet_size"] = int(words[k + 1])
            k += 2
        else:
            sys.exit(USAGE)
    if way["player"] and way["tentacle"]:
        sys.exit(USAGE)
    return way


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 3 and args[0] == "gen" and args[1].isdigit() and args[2].isdigit():
        gen(int(args[1]), int(args[2]))
    elif len(args) >= 2 and args[0] == "game":
        for case_id, answer in game(args[1], (), **options(args[2:])):
            print(case_id, answer)
    elif len(args) >= 2 and args[0] == "--mutation-check":
        mutation_check(args[1], **options(args[2:]))
    else:
        sys.exit(USAGE)
