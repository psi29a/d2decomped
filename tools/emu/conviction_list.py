# SPDX-License-Identifier: GPL-3.0-or-later
"""Bosses' Conviction on a player in game.exe as the oracle: one state list, put on a pulse, to the frame after the next.

    uv run python conviction_list.py gen 100000 1 > cases.txt     # `seq frame n level1 level2 level3 level4 armor pct`
    uv run python conviction_list.py game < cases.txt > game.txt   # each case and `| f l c d f' l' c' d'`
    ../../build/tests/test_holy_freeze_slow --conviction-list < cases.txt | grep ' | ' > d2d.txt
    uv run python conviction_list.py compare game.txt d2d.txt      # `N cases, M differ`; exit 1 on a difference or a bad input
    uv run python conviction_list.py inc 2000 1 > ../../tests/conviction_list_cases.inc

The cases are holy_freeze_slow.py's (its `gen`): a line a pulse frame (50k + 1, Conviction's perdelay 50 too), `n`
bosses with Aura Enchanted's Conviction (Skills.txt srvdofunc 66) in range pulsing in that order at their levels;
each sequence's player has armorclass (stat 0x1f) `armor` and item_armor_percent (0x10) `pct` of its own.
Each line prints the player's fireresist (stat 0x27), lightresist (0x29), coldresist (0x2b) and its defense
(FUN_006223f0) after the pulse, then the same a frame later.
Run here, game.exe's own code: the do FUN_005cf3a0 per boss up to its area walk FUN_0056b7e0 (the target record:
auratargetstate conviction, the skill and level, length FUN_0056cd50 + 1 - now at 0x5cf426..0x5cf43d, the aurastats
and their values, +0x48 set when one isn't 0), then the walk's callback FUN_005cf2a0 on the player, which puts the
record through FUN_005cedc0 (0x5cf349) -> FUN_0056e970: a unit holds one list per state; the same skill at the same
level only runs longer, a lower level than the one held is refused (0x56ead3), anything else replaces it. The list
ends with the state end event's FUN_00627460, run here at each frame looked at. The totals are FUN_00625480 on the
player's stat list (FUN_00626d40, its armorclass and item_armor_percent set with FUN_00627260). The defense is
FUN_006223f0: armorclass + dex / 4, scaled once by skill_armor_percent (Conviction's) + item_armor_percent, both
FUN_00625500 (0x622425..0x622439, 0x6224c1..0x6224ee). Hooked as in holy_freeze_slow.py (its Rig): the caster's
own aurastate FUN_0056b740, the town test, the element roll FUN_0056e0c0 (Conviction has no element), the area walk
(it hands over the record; the callback runs on the player alone), the event queue and the refresh marks.
So a boss's Conviction starts on its pulse, stays up to a pulse after the boss leaves, and a lower-level boss pulsing
while a higher one's list lasts is refused, which leaves the player uncut from the frame after until its next pulse;
its defense cut joins the player's other armor percentages, not a cut of the defense they gave.
d2d's side: the bosses as Fight::monsters beside the player, one Fight::monster_auras at the pulse's frame and the
next on the player's foe, its defense as update_fighters gives it for `armor` and `pct`; its res_total less the
foe's own, and its defense.
"""
# gaps-runs: 0056cd50 0056e970 005cedc0 005cf2a0 005cf3a0 006223f0 00625480 00625500 00626d40 00627260 00627460 00644b10 00646f20
import contextlib
import io
import random
import sys

import holy_freeze_slow as slow

USAGE = "usage: conviction_list.py gen N SEED | game < CASES | compare GAME D2D | inc N SEED"
WIDTH = 8
FIELDS = 3 + slow.SLOTS + 2
ARMOR, PCT = (100, 20000), (0, 400)     # pct >= 0: with Conviction's -100 at most, the defense stays >= 0


class Rig(slow.Rig):
    SKILL, SRVDOFUNC, DO, CALLBACK = "Conviction", "66", 0x5cf3a0, 0x5cf2a0
    STATS = (0x27, 0x29, 0x2b)

    def new_player(self, armor=0, pct=0):
        super().new_player()
        self.e.call(0x627260, self.player, 0x1f, armor, 0, limit=100000)
        self.e.call(0x627260, self.player, 0x10, pct, 0, limit=100000)

    def totals(self):
        return super().totals() + [slow.signed(self.e.call(0x6223f0, self.player, limit=200000))]


def gen(count, seed):
    """holy_freeze_slow.py's cases, each sequence's player with its own armorclass and armor % (a quarter of them 0)."""
    made = io.StringIO()
    with contextlib.redirect_stdout(made):
        slow.gen(count, seed)
    rng, seq_now, armor, pct = random.Random(f"armor {seed}"), None, 0, 0
    for line in made.getvalue().splitlines():
        seq = line.split()[0]
        if seq != seq_now:
            seq_now, armor = seq, rng.randint(*ARMOR)
            pct = 0 if rng.random() < 0.25 else rng.randint(*PCT)
        print(line, armor, pct)


def parse(line):
    field = line.split()
    if len(field) != FIELDS or not all(slow.integer(f) for f in field):
        sys.exit(f"bad case: {line.strip()!r}")
    seq, frame, levels = slow.parse(" ".join(field[:-2]))
    armor, pct = int(field[-2]), int(field[-1])
    if not ARMOR[0] <= armor <= ARMOR[1] or not PCT[0] <= pct <= PCT[1]:
        sys.exit(f"case out of range: {line.strip()!r}")
    return seq, frame, levels, armor, pct


def cases(lines):
    """Each case with what it gave on game.exe's own code: a new player for each sequence."""
    rig, seq_now, last, player = Rig(), None, 0, None
    for line in lines:
        if not line.strip():
            continue
        seq, frame, levels, armor, pct = parse(line)
        if seq != seq_now:
            rig.new_player(armor, pct)
            seq_now, player = seq, (armor, pct)
        elif frame <= last or (armor, pct) != player:
            sys.exit(f"frames out of order or the player changed within a sequence: {line.strip()!r}")
        last = frame
        yield seq, frame, levels, armor, pct, rig.run(frame, levels)


def inc(count, seed):
    made = io.StringIO()
    with contextlib.redirect_stdout(made):
        gen(count, seed)
    print("// Stock game.exe 1.14d: bosses' Conviction on a player (FUN_005cf3a0 -> FUN_005cf2a0 -> FUN_005cedc0 ->")
    print(f"// FUN_0056e970) and its defense (FUN_006223f0); generated by tools/emu/conviction_list.py inc {count} {seed}.")
    print("// seq frame n level1..4 armor pct | fire light cold defense at the pulse's frame, then the next")
    print("struct ConvictionCase { int seq, frame, n; int levels[4]; int armor, pct; int got[8]; };")
    print("constexpr ConvictionCase kConvictionCases[] = {")
    for seq, frame, levels, armor, pct, got in cases(made.getvalue().splitlines()):
        padded = levels + [0] * (slow.SLOTS - len(levels))
        print(f"    {{ {seq}, {frame}, {len(levels)}, {{ {', '.join(map(str, padded))} }}, {armor}, {pct}, "
              f"{{ {', '.join(map(str, got))} }} }},")
    print("};")


def main():
    a = sys.argv[1:]
    if not a or (a[0], len(a)) not in {("gen", 3), ("game", 1), ("compare", 3), ("inc", 3)}:
        sys.exit(USAGE)
    if a[0] == "gen":
        gen(int(a[1]), int(a[2]))
    elif a[0] == "game":
        for seq, frame, levels, armor, pct, got in cases(sys.stdin):
            padded = levels + [0] * (slow.SLOTS - len(levels))
            print(seq, frame, len(levels), *padded, armor, pct, "|", *got)
    elif a[0] == "inc":
        inc(int(a[1]), int(a[2]))
    else:
        slow.compare(a[1], a[2], WIDTH, FIELDS)


if __name__ == "__main__":
    main()
