# SPDX-License-Identifier: GPL-3.0-or-later
"""Bosses' Conviction on a mercenary's defense in game.exe as the oracle: its cut joins the merc's own armor %.

    set -o pipefail   # a failed step stops the chain: no compare of partial outputs
    uv run python merc_defense_cut.py gen 100000 1 > cases.txt &&     # `seq frame n level1 level2 level3 level4 hire armor pct`
    uv run python merc_defense_cut.py game < cases.txt > game.txt &&   # each case and `| d d'`
    ../../build/tests/test_holy_freeze_slow --merc-defense-cut < cases.txt | grep ' | ' > d2d.txt &&
    uv run python merc_defense_cut.py compare game.txt d2d.txt      # `N cases, M differ`; exit 1 on a difference or a bad input
    inc=../../tests/merc_defense_cut_cases.inc   # the tracked file replaced only on success
    uv run python merc_defense_cut.py inc 2000 1 > "$inc.tmp" && mv "$inc.tmp" "$inc" || rm -f "$inc.tmp"

The cases are merc_conviction.py's pulses (holy_freeze_slow.py's `gen`: a line a pulse frame, `n` bosses with Aura
Enchanted's Conviction in range pulsing in that order at their levels); each sequence's merc is a type-1 unit of
hireling row `hire` (merc_conviction.py's HIRES) with armorclass (stat 0x1f) `armor` and skill_armor_percent (0xab)
`pct` of its own (a Frozen Armor's, a Shout's, an aura's: all stat 0xab on its stat list).
Each line prints the merc's defense, FUN_006223f0, after the pulse, then a frame later.
Run here, game.exe's own code: merc_conviction.py's Rig (the do FUN_005cf3a0 up to its area walk, then the callback
FUN_005cf2a0 -> FUN_005cedc0 -> FUN_0056e970 on the merc; the list ended with FUN_00627460 at each frame looked at).
FUN_006223f0 takes any unit: armorclass (FUN_00625480 0x1f) + dex / 4 (none here), then FUN_00625500 0xab +
FUN_00625500 0x10 summed once (0x622425..0x622439, Conviction's list's 0xab among them), the defense scaled once by
that sum (/ 100 toward 0, 0x6224c1..0x6224ee), then armor_override_percent (none here).
So the merc's defense under a boss's Conviction is its bare defense x (100 + its own % + Conviction's) / 100, not its
scaled defense cut again.
d2d's side: merc_conviction.py's (the bosses beside the player and its merc, Fight::monster_auras at the pulse's frame
and the next on the merc's foe, Fight::merc_foe), its base defense `armor` and a state on it with skill_armor_percent
`pct`, dex 0 as the oracle's unit; the foe's defense.
"""
import contextlib
import io
import random
import sys

import holy_freeze_slow as slow
import merc_conviction

USAGE = "usage: merc_defense_cut.py gen N SEED | game < CASES | compare GAME D2D | inc N SEED"
WIDTH = 2
FIELDS = 3 + slow.SLOTS + 3
ARMOR, PCT = (100, 20000), (0, 400)     # pct >= 0: with Conviction's -100 at most, the defense stays >= 0


class Rig(merc_conviction.Rig):
    """Conviction's do and callback on a merc with its own armorclass and skill_armor_percent; its defense."""

    def new_merc(self, hire, armor=0, pct=0):
        super().new_merc(hire, 0)
        self.e.call(0x627260, self.player, 0x1f, armor, 0, limit=100000)
        self.e.call(0x627260, self.player, 0xab, pct, 0, limit=100000)

    def totals(self):
        return [slow.signed(self.e.call(0x6223f0, self.player, limit=200000))]


def gen(count, seed):
    """holy_freeze_slow.py's cases, each sequence's merc a hireling row, its armorclass and own % (a quarter of them 0)."""
    made = io.StringIO()
    with contextlib.redirect_stdout(made):
        slow.gen(count, seed)
    rng, seq_now, hire, armor, pct = random.Random(f"merc armor {seed}"), None, 0, 0, 0
    for line in made.getvalue().splitlines():
        seq = line.split()[0]
        if seq != seq_now:
            seq_now, hire, armor = seq, rng.randrange(len(merc_conviction.HIRES)), rng.randint(*ARMOR)
            pct = 0 if rng.random() < 0.25 else rng.randint(*PCT)
        print(line, hire, armor, pct)


def parse(line):
    field = line.split()
    if len(field) != FIELDS or not all(slow.integer(f) for f in field):
        sys.exit(f"bad case: {line.strip()!r}")
    seq, frame, levels = slow.parse(" ".join(field[:-3]))
    hire, armor, pct = (int(f) for f in field[-3:])
    unused = field[3 + len(levels):3 + slow.SLOTS]   # 0, as test_holy_freeze_slow --merc-defense-cut asks
    if (not 0 <= hire < len(merc_conviction.HIRES) or not ARMOR[0] <= armor <= ARMOR[1] or not PCT[0] <= pct <= PCT[1]
            or any(int(f) for f in unused)):
        sys.exit(f"case out of range: {line.strip()!r}")
    return seq, frame, levels, hire, armor, pct


def cases(lines):
    """Each case with what it gave on game.exe's own code: a new merc for each sequence."""
    rig, seq_now, last, merc = Rig(), None, 0, None
    for line in lines:
        if not line.strip():
            continue
        seq, frame, levels, hire, armor, pct = parse(line)
        if frame <= last:   # across sequences too, as test_holy_freeze_slow --merc-defense-cut
            sys.exit(f"frames out of order: {line.strip()!r}")
        if (frame + 51) * 40 >= 1 << 32:   # the next pulse's list ends a frame after it: past d2d's 32-bit clock
            sys.exit(f"the list ends past the 32-bit clock: {line.strip()!r}")
        if seq != seq_now:
            rig.new_merc(hire, armor, pct)
            seq_now, merc = seq, (hire, armor, pct)
        elif (hire, armor, pct) != merc:
            sys.exit(f"the merc changed within a sequence: {line.strip()!r}")
        last = frame
        yield seq, frame, levels, (hire, armor, pct), rig.run(frame, levels)


def inc(count, seed):
    made = io.StringIO()
    with contextlib.redirect_stdout(made):
        gen(count, seed)
    print("// Stock game.exe 1.14d: bosses' Conviction on a merc's defense (FUN_005cf3a0 -> FUN_005cf2a0 -> FUN_005cedc0,")
    print(f"// FUN_006223f0); generated by tools/emu/merc_defense_cut.py inc {count} {seed}.")
    print("// seq frame n level1..4 hire armor pct | its defense at the pulse's frame, then the next")
    print("struct MercDefenseCase { int seq, frame, n; int levels[4]; int hire, armor, pct; int got[2]; };")
    print("constexpr MercDefenseCase kMercDefenseCases[] = {")
    for seq, frame, levels, merc, got in cases(made.getvalue().splitlines()):
        padded = levels + [0] * (slow.SLOTS - len(levels))
        print(f"    {{ {seq}, {frame}, {len(levels)}, {{ {', '.join(map(str, padded))} }}, {', '.join(map(str, merc))}, "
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
        for seq, frame, levels, merc, got in cases(sys.stdin):
            padded = levels + [0] * (slow.SLOTS - len(levels))
            print(seq, frame, len(levels), *padded, *merc, "|", *got)
    elif a[0] == "inc":
        inc(int(a[1]), int(a[2]))
    else:
        slow.compare(a[1], a[2], WIDTH, FIELDS)


if __name__ == "__main__":
    main()
