# SPDX-License-Identifier: GPL-3.0-or-later
"""Is a pet's foe in melee, as its think reads it? game.exe 1.14d's FUN_00622c40(pet, foe, 0) on a wall map.

The d2d side is tests/game/test_pet_think_melee.cpp (`--think-melee`: the real Fight::pets_turn running the
Raven's think, or with `--necro` NecroPet's, and what it does next). The cases are tools/emu/player_reach.py's
(`id px py mx my msize mwalk range nwalls x y word ...`, subtiles): here the pet at (px, py), its foe at
(mx, my) of SizeX `msize`, `range` the pet's MonStats2 MeleeRng, then the wall subtiles and their collision
words. `mwalk` isn't read. `--pet-size N` is the pet's SizeX (0 when not given, as test_pet_think_melee's: the Raven's; NecroPet's
made-up row takes 2);
`--tentacle` makes the foe a Tentacle Head (class and BaseId 0x105).

    python3 player_reach.py gen N SEED > cases.tsv
    python3 pet_think_melee.py game cases.tsv --pet-size 0 > game.tsv        # `id 1`: in melee
    test_pet_think_melee --think-melee cases.tsv | grep -E '^[0-9]+ [0-9]$' > d2d.tsv
    python3 pet_think_melee.py compare game.tsv d2d.tsv                      # `N cases, M differ`
    python3 pet_think_melee.py --mutation-check cases.tsv                    # 3 mutants caught (1 with --tentacle)

A pet's think takes its foe's "in melee" from FUN_00622c40(pet, foe, 0): FUN_005dd7f0 hands it out at
0x5ddc0f (edi the searcher, esi its foe). The pet is the searcher in two calls: the pre-think FUN_005b1650
case 2 (MonAI kind 2: the Raven, the Shadows, Vines, the Cycle of Life) calls it at 0x5b16b9 into AI control
+0x18, which the Raven reads at 0x5ecd4e; the kind-0 thinks call FUN_005dde50, which passes ecx / edx on to
it (NecroPet 0x5e495d, the Spirit Wolf 0x5ed00d, Fenris 0x5ed3cd, the Grizzly 0x5ed89d). (Their own
FUN_005dd7f0 calls search round the owner, FUN_0058f0d0, and their melee outs aren't read.) FUN_005ddc30 at
0x5ddcda (the Vines call it at 0x5ec78e with the pet); the thinks ask it themselves too (Fenris 0x5ed5ef, the
Cycle of Life 0x5eca22, the pet in esi from 0x5ed2b0 / 0x5ec8d1; the Shadow Master 0x5ec594 / 0x5ec5d0). In melee is FUN_00641530's distance within MeleeRng + 1 (FUN_00622870)
and no wall of mask 0x804 on the line (FUN_00622aa0); at 0 or less always; a tentacle or its head (BaseId
0x102 / 0x105) under MeleeRng + 8, no line asked. The line printed is `id 1` in melee, `id 0` not. With
`--necro` NecroPet's think drops a foe it has no clear line to (FUN_005dc640, 0x5e4997) before it reads the
flag, so a case whose line isn't clear prints `id 2` (d2d's side prints 3 if its NecroPet still went for that foe).

What runs for real: FUN_00622c40, FUN_00463860 (a small MonStats table), FUN_00641530, FUN_00622aa0 ->
FUN_00622920 -> FUN_0064e260 (the line over the room's collision words) and, with `--necro`, FUN_005dc640
(its FUN_005dc380 and FUN_006229f0 lines, mask 0x805). Hooked, as tools/emu/pet_hit_reach.py's rig: a unit's
room FUN_00620bb0 (the one room), its size FUN_00620510 and the MeleeRng FUN_00622870.
"""
import sys

from pet_hit_reach import Rig, parse
from player_reach import lines_of

REACH, CLEAR = 0x622C40, 0x5DC640
TENTACLE = 0x105
MUTATIONS = (                     # (patches, what they do, whether a tentacle foe shows it: its case comes first)
    (((0x622CD2, b"\x68\x00\x00\x00\x00"),), "the line test's mask 0 (no wall cuts it)", False),
    (((0x622CAC, b"\x8d\x5c\x10\x02"),), "FUN_00622c40's reach one wider (range + extra + 2)", False),
    (((0x622CB7, b"\x90\x90"),), "no 'at 0 or less always' (0x622cb7 jle dropped)", False),
    (((0x622C9F, b"\x90\x90"),), "no tentacle case (0x622c9f jg dropped: a tentacle asked as any foe)", True),
)

class ThinkRig(Rig):
    """pet_hit_reach's pet and foe; the foe a Tentacle Head if asked."""

    def __init__(self, patches=(), pet_size=0, player=False, tentacle=False):
        """Load game.exe, patch it, build the units, give the paths their room and unit (FUN_005dc640 reads them)."""
        super().__init__(patches, pet_size, player)
        e = self.e
        if not patches and e.read(0x622CA1, 12) != b"\x56\xe8\xc9\xfb\xff\xff\x8b\x55\x10\x57\x56\x8d":
            raise SystemExit("pet_think_melee: FUN_00622c40's reach isn't where expected in this game.exe")
        if tentacle:
            e.w32(self.foe + 4, TENTACLE)
        for unit, path in ((self.pet, self.pet_path), (self.foe, self.foe_path)):
            e.w32(path + 0x1C, self.room)
            e.w32(path + 0x30, unit)

    def melee(self, fields, necro=False):
        """1 when FUN_00622c40(pet, foe, 0) holds, else 0; with `necro`, 2 when FUN_005dc640 finds no clear line."""
        e, cur = self.e, self.cur
        px, py, mx, my, size, _walk, reach, walls = fields[:8]
        grid = bytearray(64 * 64 * 2)
        for k in range(walls):
            x, y, word = fields[8 + 3 * k:11 + 3 * k]
            grid[(y * 64 + x) * 2:(y * 64 + x) * 2 + 2] = word.to_bytes(2, "little")
        e.mu.mem_write(self.words, bytes(grid))
        for path, x, y in ((self.pet_path, px, py), (self.foe_path, mx, my)):
            e.w32(path, (x << 16) | 0x8000)
            e.w32(path + 4, (y << 16) | 0x8000)
        cur.update(size=size, range=reach)
        if necro and not e.call(CLEAR, ecx=self.pet, edx=self.foe, require_return=True) & 0xFF:
            return 2
        return int(bool(e.call(REACH, self.pet, self.foe, 0, require_return=True)))


def game(path, patches=(), pet_size=0, player=False, tentacle=False, necro=False):
    """Each case's answer (melee 1 / 0, 2 no clear line with `necro`) as a list of (id, answer)."""
    rig, answers = ThinkRig(patches, pet_size, player, tentacle), []
    for line in lines_of(path):
        fields = parse(line)
        if fields is None:
            continue
        answers.append((fields[0], rig.melee(fields[1:], necro)))
    return answers


def mutation_check(path, **way):
    """game.exe on the cases, then each mutant, which must answer some case differently."""
    stock = game(path, (), **way)
    melee = sum(answer == 1 for _, answer in stock)
    if not stock or melee == 0 or melee == len(stock):
        sys.exit(f"mismatch: {len(stock)} cases, {melee} in melee")
    print(f"ok: {len(stock)} cases, {melee} in melee")
    for patches, what, shown_by_tentacle in MUTATIONS:
        if shown_by_tentacle != way.get("tentacle", False):
            continue
        if game(path, patches, **way) == stock:
            sys.exit(f"not caught: {what}")
        print(f"caught: {what}")


def compare(game_path, d2d_path):
    """`N cases, M differ`; exit 1 when any differ, on an empty or unequal file, a malformed line or ids out of step."""
    def rows(path):
        out = []
        for number, line in enumerate(lines_of(path), 1):
            words = line.split()
            if len(words) != 2 or not words[0].isdigit() or words[1] not in ("0", "1", "2", "3"):
                sys.exit(f"{path}:{number}: malformed line {line.strip()!r}")
            out.append((int(words[0]), int(words[1])))
        return out
    left, right = rows(game_path), rows(d2d_path)
    if not left or len(left) != len(right):
        sys.exit(f"empty or unequal files: {len(left)} and {len(right)} lines")
    if any(a[0] != b[0] for a, b in zip(left, right)):
        sys.exit("ids out of step")
    bad = sum(a[1] != b[1] for a, b in zip(left, right))
    print(f"{len(left)} cases, {bad} differ")
    return 1 if bad else 0


USAGE = ("usage: pet_think_melee.py (game | --mutation-check) CASES [--pet-size N] [--player] [--tentacle] [--necro]"
         " | compare GAME D2D")


def options(words):
    """The way a case runs, from the words after CASES."""
    way, k = {"pet_size": 0, "player": False, "tentacle": False, "necro": False}, 0
    while k < len(words):
        if words[k] in ("--player", "--tentacle", "--necro"):
            way[words[k][2:]] = True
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
    if len(args) >= 2 and args[0] == "game":
        for case_id, answer in game(args[1], (), **options(args[2:])):
            print(case_id, answer)
    elif len(args) >= 2 and args[0] == "--mutation-check":
        mutation_check(args[1], **options(args[2:]))
    elif len(args) == 3 and args[0] == "compare":
        sys.exit(compare(args[1], args[2]))
    else:
        sys.exit(USAGE)
