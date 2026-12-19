# SPDX-License-Identifier: GPL-3.0-or-later
"""Bosses' Holy Freeze on a mercenary in game.exe as the oracle: one state list, put on a pulse, to the frame after the next.

    set -o pipefail   # a failed step stops the chain: no compare of partial outputs
    uv run python merc_holy_freeze.py gen 100000 1 > cases.txt &&     # `seq frame n level1 level2 level3 level4 hire`
    uv run python merc_holy_freeze.py game < cases.txt > game.txt &&   # each case and `| v a o v' a' o'`
    ../../build/tests/test_holy_freeze_slow --merc-holy-freeze < cases.txt | grep ' | ' > d2d.txt &&
    uv run python merc_holy_freeze.py compare game.txt d2d.txt      # `N cases, M differ`; exit 1 on a difference or a bad input
    inc=../../tests/merc_holy_freeze_cases.inc   # the tracked file replaced only on success
    uv run python merc_holy_freeze.py inc 2000 1 > "$inc.tmp" && mv "$inc.tmp" "$inc" || rm -f "$inc.tmp"

The cases are holy_freeze_slow.py's (its `gen`): a line a pulse frame (50k + 1, Holy Freeze's perdelay 50), `n` bosses
with Aura Enchanted's Holy Freeze (Skills.txt srvdofunc 81) in range pulsing in that order at their levels; each
sequence's merc is a type-1 unit of hireling row `hire` (0..4: MonStats 0x10f, 0x152, 0x167, 0x230, 0x231, the rows
FUN_0063ee90 names a hireling's act).
Each line prints the merc's velocitypercent (stat 0x43), attackrate (0x44) and other_animrate (0x45) after the pulse,
then the same a frame later.
Run here, game.exe's own code: holy_freeze_slow.py's Rig (the do FUN_005d0920 up to its area walk, then the walk's
callback FUN_005d07c0) on the merc instead of a player. The callback skips a monster whose MonStats coldeffect isn't
below 0 (0x5d0811..0x5d081d; these rows' is -50); FUN_005cedc0 -> FUN_0056e970 puts the list on a monster unit as on a
player once its MonStats row passes 0x56e9c7..0x56ea08 (these rows do): one list per state, the same skill at the same
level only runs longer, a lower level than the one held is refused (0x56ead3), anything else replaces it, to the frame
after the next pulse (FUN_0056cd50 + 1 - now). FUN_005cedc0 holds velocitypercent and attackrate to at least
FUN_0057af30's floor, for a monster its MonStats coldeffect on the game's difficulty (0x57af30.., -50 for these rows),
and writes attackrate as other_animrate too. The list ends with FUN_00627460, run here at each frame looked at.
Hooked as in holy_freeze_slow.py (its Rig).
FUN_00623f50 reads these stats for a monster unit's mode rate: 0x43 for a moving mode (0x624140), 0x44 for an attack
(0x624202), 0x45 for the other modes (0x624336).
So a boss's Holy Freeze slows the merc from its pulse, stays up to a pulse after the boss leaves, and a lower-level
boss pulsing while a higher one's list lasts is refused, which leaves the merc unslowed from the frame after until its
next pulse.
d2d's side: the bosses as Fight::monsters beside the player and its merc (no gear, curse or state of its own), one
Fight::monster_auras at the pulse's frame and the next on the merc's foe (Fight::merc_foe); its velocitypercent,
attackrate and other_animrate (Fight::merc_state_stats).
"""
import contextlib
import io
import random
import sys

import holy_freeze_slow as slow

USAGE = "usage: merc_holy_freeze.py gen N SEED | game < CASES | compare GAME D2D | inc N SEED"
WIDTH = 6
FIELDS = 3 + slow.SLOTS + 1
HIRES = (0x10f, 0x152, 0x167, 0x230, 0x231)     # roguehire, act2hire, act3hire, act5hire1, act5hire2


class Rig(slow.Rig):
    """Holy Freeze's do and callback on a merc: a type-1 unit of a hireling row."""

    def new_merc(self, hire):
        e = self.e
        self.player = e.alloc(0x200)
        e.w32(self.player, slow.MONSTER)
        e.w32(self.player + 4, HIRES[hire])
        e.w32(self.player + 0xc, 2)
        e.call(0x626d40, self.player, 0, 0, 0, limit=100000)
        if not e.r32(self.player + 0x5c):
            sys.exit("FUN_00626d40 made no stat list")
        if e.call(0x63ee90, self.player, limit=10000) == 0:
            sys.exit(f"MonStats row {HIRES[hire]:#x} is not a hireling's (FUN_0063ee90)")


def gen(count, seed):
    """holy_freeze_slow.py's cases, each sequence's merc a hireling row."""
    made = io.StringIO()
    with contextlib.redirect_stdout(made):
        slow.gen(count, seed)
    rng, seq_now, hire = random.Random(f"merc hf {seed}"), None, 0
    for line in made.getvalue().splitlines():
        seq = line.split()[0]
        if seq != seq_now:
            seq_now, hire = seq, rng.randrange(len(HIRES))
        print(line, hire)


def parse(line):
    field = line.split()
    if len(field) != FIELDS or not all(slow.integer(f) for f in field):
        sys.exit(f"bad case: {line.strip()!r}")
    seq, frame, levels = slow.parse(" ".join(field[:-1]))
    hire = int(field[-1])
    unused = field[3 + len(levels):3 + slow.SLOTS]   # 0, as test_holy_freeze_slow --merc-holy-freeze asks
    if not 0 <= hire < len(HIRES) or any(int(f) for f in unused):
        sys.exit(f"case out of range: {line.strip()!r}")
    return seq, frame, levels, hire


def cases(lines):
    """Each case with what it gave on game.exe's own code: a new merc for each sequence."""
    rig, seq_now, last, merc = Rig(), None, 0, None
    for line in lines:
        if not line.strip():
            continue
        seq, frame, levels, hire = parse(line)
        if frame <= last:   # across sequences too, as test_holy_freeze_slow --merc-holy-freeze
            sys.exit(f"frames out of order: {line.strip()!r}")
        if (frame + 51) * 40 >= 1 << 32:   # the next pulse's list ends a frame after it: past d2d's 32-bit clock
            sys.exit(f"the list ends past the 32-bit clock: {line.strip()!r}")
        if seq != seq_now:
            rig.new_merc(hire)
            seq_now, merc = seq, hire
        elif hire != merc:
            sys.exit(f"the merc changed within a sequence: {line.strip()!r}")
        last = frame
        yield seq, frame, levels, hire, rig.run(frame, levels)


def inc(count, seed):
    made = io.StringIO()
    with contextlib.redirect_stdout(made):
        gen(count, seed)
    print("// Stock game.exe 1.14d: bosses' Holy Freeze on a merc (FUN_005d0920 -> FUN_005d07c0 -> FUN_005cedc0 ->")
    print(f"// FUN_0056e970); generated by tools/emu/merc_holy_freeze.py inc {count} {seed}.")
    print("// seq frame n level1..4 hire | velocity attack other at the pulse's frame, then the next")
    print("struct MercHolyFreezeCase { int seq, frame, n; int levels[4]; int hire; int got[6]; };")
    print("constexpr MercHolyFreezeCase kMercHolyFreezeCases[] = {")
    for seq, frame, levels, hire, got in cases(made.getvalue().splitlines()):
        padded = levels + [0] * (slow.SLOTS - len(levels))
        print(f"    {{ {seq}, {frame}, {len(levels)}, {{ {', '.join(map(str, padded))} }}, {hire}, "
              f"{{ {', '.join(map(str, got))} }} }},")
    print("};")


def main():
    a = sys.argv[1:]
    if not a or (a[0], len(a)) not in {("gen", 3), ("game", 1), ("compare", 3), ("inc", 3)}:
        sys.exit(USAGE)
    if a[0] == "gen":
        gen(int(a[1]), int(a[2]))
    elif a[0] == "game":
        for seq, frame, levels, hire, got in cases(sys.stdin):
            padded = levels + [0] * (slow.SLOTS - len(levels))
            print(seq, frame, len(levels), *padded, hire, "|", *got)
    elif a[0] == "inc":
        inc(int(a[1]), int(a[2]))
    else:
        slow.compare(a[1], a[2], WIDTH, FIELDS)


if __name__ == "__main__":
    main()
