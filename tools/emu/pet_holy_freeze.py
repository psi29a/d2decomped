# SPDX-License-Identifier: GPL-3.0-or-later
"""Bosses' Holy Freeze on a player's pet in game.exe as the oracle: one state list, put on a pulse, to the frame after the next.

    set -o pipefail   # a failed step stops the chain: no compare of partial outputs
    uv run python pet_holy_freeze.py gen 100000 1 > cases.txt &&     # `seq frame n level1 level2 level3 level4 row diff`
    uv run python pet_holy_freeze.py game < cases.txt > game.txt &&   # each case and `| v a o v' a' o'`
    ../../build/tests/test_holy_freeze_slow --pet-holy-freeze < cases.txt | grep ' | ' > d2d.txt &&
    uv run python pet_holy_freeze.py compare game.txt d2d.txt      # `N cases, M differ`; exit 1 on a difference or a bad input
    inc=../../tests/pet_holy_freeze_cases.inc   # the tracked file replaced only on success
    uv run python pet_holy_freeze.py inc 2000 1 > "$inc.tmp" && mv "$inc.tmp" "$inc" || rm -f "$inc.tmp"

The cases are holy_freeze_slow.py's (its `gen`): a line a pulse frame (50k + 1, Holy Freeze's perdelay 50), `n` bosses
with Aura Enchanted's Holy Freeze (Skills.txt srvdofunc 81) in range pulsing in that order at their levels; each
sequence's pet is a type-1 unit of MonStats row `row` in a game of difficulty `diff` (game +0x6d): half the sequences
a summon's row (PETS: the golems, Hydras, Decoy, Valkyrie, the Necromancer's skeleton and mage, the Shadows, the
Druid's summons), half any row (a revived monster is one of its own row).
Each line prints the pet's velocitypercent (stat 0x43), attackrate (0x44) and other_animrate (0x45) after the pulse,
then the same a frame later.
Run here, game.exe's own code: holy_freeze_slow.py's Rig (the do FUN_005d0920 up to its area walk, then the walk's
callback FUN_005d07c0) on the pet instead of a player. Nothing in that callback or under it reads who owns the unit.
The callback skips a monster whose MonStats coldeffect on the game's difficulty isn't below 0 (0x5d0811..0x5d081d;
Hydra's is blank, 0); FUN_005cedc0 -> FUN_0056e970 puts the list on a monster unit as on a player unless its MonStats
row has npc (+0xd & 1, 0x56e9eb..0x56e9f4) or its MonStats2 row lacks isAtt (FUN_00451fe0, +5 & 2, 0x56e9f6..0x56ea08):
one list per state, the same skill at the same level only runs longer, a lower level than the one held is refused
(0x56ead3), anything else replaces it, to the frame after the next pulse (FUN_0056cd50 + 1 - now). FUN_005cedc0 holds
velocitypercent and attackrate to at least FUN_0057af30's floor, for a monster its MonStats coldeffect on the game's
difficulty (0x57af5e..0x57af62), and writes attackrate as other_animrate too. The list ends with FUN_00627460, run
here at each frame looked at.
Hooked as in holy_freeze_slow.py (its Rig).
FUN_00623f50 reads these stats for a monster unit's mode rate: 0x43 for a moving mode (0x624140), 0x44 for an attack
(0x624202), 0x45 for the other modes (0x624336).
So a boss's Holy Freeze slows a pet whose row takes it from its pulse, as it does the merc, and stays up to a pulse
after the boss leaves.
d2d's side: the bosses as Fight::monsters on a Fight::Pet of that row and difficulty beside the player (no buff or
curse of its own), one Fight::monster_auras at the pulse's frame and the next on the player's and the pet's foes
(Fight::pet_foe), the pet's list ended at its frame (Fight::pet_holy_freeze_end); its velocitypercent, attackrate and
other_animrate (Fight::pet_buff_stat).
"""
import contextlib
import io
import random
import sys

import holy_freeze_slow as slow

USAGE = "usage: pet_holy_freeze.py gen N SEED | game < CASES | compare GAME D2D | inc N SEED"
WIDTH = 6
FIELDS = 3 + slow.SLOTS + 2
ROWS = 734                  # MonStats.txt's rows in 1.14d (the loaded table's count, [0x744304] +0xa80, checked)
PETS = (0x121, 0x122, 0x123, 0x124, 0x15f, 0x160, 0x161, 0x164, 0x165, 0x16b, 0x16c,   # golems, hydra1..3, dopplezon,
        0x1a1, 0x1a2, 0x1a3, 0x1a4, 0x1a5, 0x1a6, 0x1a7, 0x1a8, 0x1a9, 0x1aa, 0x1ab, 0x1ac)   # valkyrie, necroskeleton,
#       necromage, shadowwarrior, shadowmaster, druidhawk .. druidbear


class Rig(slow.Rig):
    """Holy Freeze's do and callback on a pet: a type-1 unit of a MonStats row."""

    def __init__(self):
        super().__init__()
        rows = self.e.r32(self.e.r32(0x744304) + 0xa80)
        if rows != ROWS:
            sys.exit(f"MonStats has {rows} rows, not {ROWS}")

    def new_pet(self, row, diff):
        e = self.e
        e.mu.mem_write(self.game + 0x6d, bytes([diff]))
        self.player = e.alloc(0x200)
        e.w32(self.player, slow.MONSTER)
        e.w32(self.player + 4, row)
        e.w32(self.player + 0xc, 3)
        e.call(0x626d40, self.player, 0, 0, 0, limit=100000)
        if not e.r32(self.player + 0x5c):
            sys.exit("FUN_00626d40 made no stat list")


def gen(count, seed):
    """holy_freeze_slow.py's cases, each sequence's pet a row and a difficulty."""
    made = io.StringIO()
    with contextlib.redirect_stdout(made):
        slow.gen(count, seed)
    rng, seq_now, pet = random.Random(f"pet hf {seed}"), None, (0, 0)
    for line in made.getvalue().splitlines():
        seq = line.split()[0]
        if seq != seq_now:
            seq_now = seq
            pet = (rng.choice(PETS) if rng.random() < 0.5 else rng.randrange(ROWS), rng.randrange(3))
        print(line, *pet)


def parse(line):
    field = line.split()
    if len(field) != FIELDS or not all(slow.integer(f) for f in field):
        sys.exit(f"bad case: {line.strip()!r}")
    seq, frame, levels = slow.parse(" ".join(field[:-2]))
    row, diff = int(field[-2]), int(field[-1])
    unused = field[3 + len(levels):3 + slow.SLOTS]   # 0, as test_holy_freeze_slow --pet-holy-freeze asks
    if not 0 <= row < ROWS or not 0 <= diff <= 2 or any(int(f) for f in unused):
        sys.exit(f"case out of range: {line.strip()!r}")
    return seq, frame, levels, row, diff


def cases(lines):
    """Each case with what it gave on game.exe's own code: a new pet for each sequence."""
    rig, seq_now, last, pet = Rig(), None, 0, None
    for line in lines:
        if not line.strip():
            continue
        seq, frame, levels, row, diff = parse(line)
        if frame <= last:   # across sequences too, as test_holy_freeze_slow --pet-holy-freeze
            sys.exit(f"frames out of order: {line.strip()!r}")
        if (frame + 51) * 40 >= 1 << 32:   # the next pulse's list ends a frame after it: past d2d's 32-bit clock
            sys.exit(f"the list ends past the 32-bit clock: {line.strip()!r}")
        if seq != seq_now:
            rig.new_pet(row, diff)
            seq_now, pet = seq, (row, diff)
        elif (row, diff) != pet:
            sys.exit(f"the pet changed within a sequence: {line.strip()!r}")
        last = frame
        yield seq, frame, levels, row, diff, rig.run(frame, levels)


def inc(count, seed):
    made = io.StringIO()
    with contextlib.redirect_stdout(made):
        gen(count, seed)
    print("// Stock game.exe 1.14d: bosses' Holy Freeze on a pet (FUN_005d0920 -> FUN_005d07c0 -> FUN_005cedc0 ->")
    print(f"// FUN_0056e970); generated by tools/emu/pet_holy_freeze.py inc {count} {seed}.")
    print("// seq frame n level1..4 row diff | velocity attack other at the pulse's frame, then the next")
    print("struct PetHolyFreezeCase { int seq, frame, n; int levels[4]; int row, diff; int got[6]; };")
    print("constexpr PetHolyFreezeCase kPetHolyFreezeCases[] = {")
    for seq, frame, levels, row, diff, got in cases(made.getvalue().splitlines()):
        padded = levels + [0] * (slow.SLOTS - len(levels))
        print(f"    {{ {seq}, {frame}, {len(levels)}, {{ {', '.join(map(str, padded))} }}, {row}, {diff}, "
              f"{{ {', '.join(map(str, got))} }} }},")
    print("};")


def main():
    a = sys.argv[1:]
    if not a or (a[0], len(a)) not in {("gen", 3), ("game", 1), ("compare", 3), ("inc", 3)}:
        sys.exit(USAGE)
    if a[0] in ("gen", "inc") and not all(slow.integer(f) for f in a[1:]):
        sys.exit(USAGE)
    if a[0] == "gen":
        gen(int(a[1]), int(a[2]))
    elif a[0] == "game":
        for seq, frame, levels, row, diff, got in cases(sys.stdin):
            padded = levels + [0] * (slow.SLOTS - len(levels))
            print(seq, frame, len(levels), *padded, row, diff, "|", *got)
    elif a[0] == "inc":
        inc(int(a[1]), int(a[2]))
    else:
        slow.compare(a[1], a[2], WIDTH, FIELDS)


if __name__ == "__main__":
    main()
