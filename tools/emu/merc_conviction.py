# SPDX-License-Identifier: GPL-3.0-or-later
"""Bosses' Conviction on a mercenary in game.exe as the oracle: one state list, put on a pulse, to the frame after the next.

    set -o pipefail   # a failed step stops the chain: no compare of partial outputs
    uv run python merc_conviction.py gen 100000 1 > cases.txt &&     # `seq frame n level1 level2 level3 level4 hire res`
    uv run python merc_conviction.py game < cases.txt > game.txt &&   # each case and `| f l c f' l' c'`
    ../../build/tests/test_holy_freeze_slow --merc-conviction < cases.txt | grep ' | ' > d2d.txt &&
    uv run python merc_conviction.py compare game.txt d2d.txt      # `N cases, M differ`; exit 1 on a difference or a bad input
    inc=../../tests/merc_conviction_cases.inc   # the tracked file replaced only on success
    uv run python merc_conviction.py inc 2000 1 > "$inc.tmp" && mv "$inc.tmp" "$inc" || rm -f "$inc.tmp"

The cases are holy_freeze_slow.py's (its `gen`): a line a pulse frame (50k + 1, Conviction's perdelay 50), `n` bosses
with Aura Enchanted's Conviction (Skills.txt srvdofunc 66) in range pulsing in that order at their levels; each
sequence's merc is a type-1 unit of hireling row `hire` (0..4: MonStats 0x10f, 0x152, 0x167, 0x230, 0x231, the rows
FUN_0063ee90 names a hireling's act) with its own fire, lightning and cold resist `res` (0..150).
Each line prints the merc's fireresist (stat 0x27), lightresist (0x29) and coldresist (0x2b) less its own, after the
pulse, then the same a frame later.
Run here, game.exe's own code: conviction_list.py's Rig (the do FUN_005cf3a0 up to its area walk, then the walk's
callback FUN_005cf2a0) on the merc instead of a player. The callback takes any unit (no type test); FUN_005cedc0 ->
FUN_0056e970 puts the list on a monster unit as on a player once its MonStats row passes 0x56e9c7..0x56ea08 (these
rows do): one list per state, the same skill at the same level only runs longer, a lower level than the one held is
refused (0x56ead3), anything else replaces it, to the frame after the next pulse (FUN_0056cd50 + 1 - now). Each
resist value goes through FUN_005c3540 (0x5ceeae), which cuts a monster's to a fifth on a base of 100 or more but not a
hireling's (FUN_0063ee90 != 0, 0x5c3571). The list ends with FUN_00627460, run here at each frame looked at.
Hooked as in holy_freeze_slow.py (its Rig).
So a boss's Conviction on the merc starts on its pulse, stays up to a pulse after the boss leaves, and a lower-level
boss pulsing while a higher one's list lasts is refused, which leaves the merc uncut from the frame after until its
next pulse.
d2d's side: the bosses as Fight::monsters beside the player and its merc, one Fight::monster_auras at the pulse's frame
and the next on the merc's foe (Fight::merc_foe, its resist `res`); its res_total less the foe's own.
"""
import contextlib
import io
import random
import sys

import conviction_list
import holy_freeze_slow as slow

USAGE = "usage: merc_conviction.py gen N SEED | game < CASES | compare GAME D2D | inc N SEED"
WIDTH = 6
FIELDS = 3 + slow.SLOTS + 2
HIRES = (0x10f, 0x152, 0x167, 0x230, 0x231)     # roguehire, act2hire, act3hire, act5hire1, act5hire2
RES = (0, 150)
RESISTS = (0x27, 0x29, 0x2b)


class Rig(conviction_list.Rig):
    """Conviction's do and callback on a merc: a type-1 unit of a hireling row with its own resists."""
    STATS = RESISTS

    def new_merc(self, hire, res):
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
        for stat in RESISTS:
            e.call(0x627260, self.player, stat, res, 0, limit=100000)
        self.res = res

    def totals(self):
        return [value - self.res for value in slow.Rig.totals(self)]


def gen(count, seed):
    """holy_freeze_slow.py's cases, each sequence's merc a hireling row and its own resist (a quarter of them 0)."""
    made = io.StringIO()
    with contextlib.redirect_stdout(made):
        slow.gen(count, seed)
    rng, seq_now, hire, res = random.Random(f"merc {seed}"), None, 0, 0
    for line in made.getvalue().splitlines():
        seq = line.split()[0]
        if seq != seq_now:
            seq_now, hire = seq, rng.randrange(len(HIRES))
            res = 0 if rng.random() < 0.25 else rng.choice((rng.randint(*RES), 100, 150))
        print(line, hire, res)


def parse(line):
    field = line.split()
    if len(field) != FIELDS or not all(slow.integer(f) for f in field):
        sys.exit(f"bad case: {line.strip()!r}")
    seq, frame, levels = slow.parse(" ".join(field[:-2]))
    hire, res = int(field[-2]), int(field[-1])
    unused = field[3 + len(levels):3 + slow.SLOTS]   # 0, as test_holy_freeze_slow --merc-conviction asks
    if not 0 <= hire < len(HIRES) or not RES[0] <= res <= RES[1] or any(int(f) for f in unused):
        sys.exit(f"case out of range: {line.strip()!r}")
    return seq, frame, levels, hire, res


def cases(lines):
    """Each case with what it gave on game.exe's own code: a new merc for each sequence."""
    rig, seq_now, last, merc = Rig(), None, 0, None
    for line in lines:
        if not line.strip():
            continue
        seq, frame, levels, hire, res = parse(line)
        if frame <= last:   # across sequences too, as test_holy_freeze_slow --merc-conviction
            sys.exit(f"frames out of order: {line.strip()!r}")
        if (frame + 51) * 40 >= 1 << 32:   # the next pulse's list ends a frame after it: past d2d's 32-bit clock
            sys.exit(f"the list ends past the 32-bit clock: {line.strip()!r}")
        if seq != seq_now:
            rig.new_merc(hire, res)
            seq_now, merc = seq, (hire, res)
        elif (hire, res) != merc:
            sys.exit(f"the merc changed within a sequence: {line.strip()!r}")
        last = frame
        yield seq, frame, levels, hire, res, rig.run(frame, levels)


def inc(count, seed):
    made = io.StringIO()
    with contextlib.redirect_stdout(made):
        gen(count, seed)
    print("// Stock game.exe 1.14d: bosses' Conviction on a merc (FUN_005cf3a0 -> FUN_005cf2a0 -> FUN_005cedc0 ->")
    print(f"// FUN_0056e970); generated by tools/emu/merc_conviction.py inc {count} {seed}.")
    print("// seq frame n level1..4 hire res | fire light cold cut at the pulse's frame, then the next")
    print("struct MercConvictionCase { int seq, frame, n; int levels[4]; int hire, res; int got[6]; };")
    print("constexpr MercConvictionCase kMercConvictionCases[] = {")
    for seq, frame, levels, hire, res, got in cases(made.getvalue().splitlines()):
        padded = levels + [0] * (slow.SLOTS - len(levels))
        print(f"    {{ {seq}, {frame}, {len(levels)}, {{ {', '.join(map(str, padded))} }}, {hire}, {res}, "
              f"{{ {', '.join(map(str, got))} }} }},")
    print("};")


def main():
    a = sys.argv[1:]
    if not a or (a[0], len(a)) not in {("gen", 3), ("game", 1), ("compare", 3), ("inc", 3)}:
        sys.exit(USAGE)
    if a[0] == "gen":
        gen(int(a[1]), int(a[2]))
    elif a[0] == "game":
        for seq, frame, levels, hire, res, got in cases(sys.stdin):
            padded = levels + [0] * (slow.SLOTS - len(levels))
            print(seq, frame, len(levels), *padded, hire, res, "|", *got)
    elif a[0] == "inc":
        inc(int(a[1]), int(a[2]))
    else:
        slow.compare(a[1], a[2], WIDTH, FIELDS)


if __name__ == "__main__":
    main()
