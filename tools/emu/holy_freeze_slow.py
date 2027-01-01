# SPDX-License-Identifier: GPL-3.0-or-later
"""Bosses' Holy Freeze on a player in game.exe as the oracle: one state list, put on a pulse, to the frame after the next.

    uv run python holy_freeze_slow.py gen 100000 1 > cases.txt     # `seq frame n level1 level2 level3 level4`
    uv run python holy_freeze_slow.py game < cases.txt > game.txt   # each case and `| v a o v' a' o'`
    ../../build/tests/test_holy_freeze_slow --holy-freeze-slow < cases.txt | grep ' | ' > d2d.txt
    uv run python holy_freeze_slow.py compare game.txt d2d.txt      # `N cases, M differ`; exit 1 on a difference or a bad input

A sequence (`seq`) is one player and the bosses (monsters with Aura Enchanted's Holy Freeze, Skills.txt srvdofunc
81) about it, a line a pulse: at game frame `frame` (every Holy Freeze pulses on the frames 50k + 1, perdelay 50:
FUN_0056cda0) `n` bosses in range pulse, in that order, at levels `level1..`. Each line prints the player's
velocitypercent (stat 0x43), attackrate (0x44) and other_animrate (0x45) after the pulse, then the same a frame later.
Run here, game.exe's own code: the do FUN_005d0920 per boss up to its area walk FUN_0056b7e0, then the target
callback that walk runs on each unit it takes, FUN_005d07c0, on the player. That puts the skill's auratargetstate
(holywindcold, 0x2c) through FUN_005cedc0 -> FUN_0056e970: a unit holds one list per state (FUN_006256b0); the same
skill at the same level only runs longer, a lower level than the one held is refused (0x56ead3), anything else
replaces it. FUN_005cedc0 then sets (FUN_00627150, not adds) each aurastat on that list, velocitypercent and
attackrate held to at least FUN_0057af30's floor (0x5cef00..0x5cef14: -50 for a unit that isn't a monster), attackrate
as other_animrate too, then other_animrate's own unfloored value over it.
The list lasts to the frame after the next pulse (FUN_0056cd50 + 1, 0x5d09ab..0x5d09bd), removed by the state end
event's FUN_00627460, run here at each frame looked at. The totals are FUN_00625480 on the player's own stat list
(FUN_00626d40). All these and the stat-list code under them run for real on the loaded tables (drlg.boot).
Hooked (inputs and side effects, not the claim): the caster's own aurastate FUN_0056b740, the town test
FUN_00620bb0 / FUN_0061ab00 (out of town), the cold hit's record FUN_0056e0c0 (none), the area walk FUN_0056b7e0
(it hands over the target record; this script runs the callback on the player, the one unit in range), the event
queue FUN_005417d0, the state-changed mark FUN_00639e30, the rate refresh FUN_00623f50, FUN_0064c040 and the unit's
game FUN_00554010.
So a boss's slow starts on its pulse, not as the player comes in range; it stays up to a pulse after the boss
leaves; and a lower-level boss pulsing while a higher one's list lasts is refused, which leaves the player unslowed
from the frame after until its next pulse.
d2d's side: the bosses as Fight::monsters beside the player, one Fight::monster_auras and update_fighters at the
pulse's frame and the next; the player's velocity_pct, sias and other_rate less their values with no boss.
"""
# gaps-runs: 0056cd50 0056e970 0057af30 005cedc0 005d07c0 005d0920 00625480 006256b0 00626d40 00627150 00627460 00644b10 00644b70 00644c90 00645bc0 00646c00 00646f20
import random
import sys

USAGE = "usage: holy_freeze_slow.py gen N SEED | game < CASES | compare GAME D2D"
PERIOD = 50                 # Holy Freeze's perdelay
SLOTS = 4
PLAYER, MONSTER = 0, 1


def level(rng):
    """A boss's aura level (1..99, boss_aura), mostly under 13: from 13 on -dm34 passes the -50 floor."""
    return rng.randint(1, 12) if rng.random() < 0.75 else rng.randint(1, 99)


def gen(count, seed):
    rng = random.Random(seed)
    frame, seq, made = 1, 0, 0
    while made < count:
        seq += 1
        frame += PERIOD * rng.randint(2, 4)        # the last sequence's list is gone
        pool = [level(rng) for _ in range(rng.randint(1, 3))]
        for _ in range(rng.randint(1, 8)):
            if made == count:
                break
            n = rng.choice((0, 1, 1, 2, 2, 2, 3, 4))
            levels = [rng.choice(pool) if rng.random() < 0.7 else level(rng) for _ in range(n)]
            print(seq, frame, n, *(levels + [0] * (SLOTS - n)))
            made += 1
            frame += PERIOD * rng.choice((1, 1, 1, 2, 3))
    if frame * 40 >= 1 << 32:
        sys.exit("frames past d2d's millisecond clock")


def signed(value):
    return value - (1 << 32) if value & 0x80000000 else value


class Rig:
    """An enemy aura's do and target callback on one player; conviction_list.py runs Conviction's (do 66) on it."""
    SKILL, SRVDOFUNC, DO, CALLBACK = "Holy Freeze", "81", 0x5d0920, 0x5d07c0
    STATS = (0x43, 0x44, 0x45)

    def __init__(self):
        import drlg
        e = self.e = drlg.boot()
        self.skill = self.aura_skill(e)
        self.game = e.alloc(0x400)
        self.casters = [e.alloc(0x200) for _ in range(SLOTS)]
        for k, caster in enumerate(self.casters):
            e.w32(caster, MONSTER)
            e.w32(caster + 0xc, 100 + k)
        self.record, self.context = e.alloc(0x50), e.alloc(0x10)
        self.taken = None
        self.player = None
        hooks = ((0x56b740, lambda _e: 0, 2), (0x620bb0, lambda _e: 0, 1), (0x61ab00, lambda _e: 0, 1),
                 (0x56e0c0, lambda _e: 0, 2), (0x56b7e0, self.walk, 9), (0x5417d0, lambda _e: 0, 4),
                 (0x639e30, lambda _e: 0, 3), (0x623f50, lambda _e: 0, 3), (0x64c040, lambda _e: 0, 1),
                 (0x554010, lambda _e: self.game, 0))
        for address, fn, nstack in hooks:
            e.hook(address, fn, nstack)

    def aura_skill(self, e):
        lines = e.mpq_file("data\\global\\excel\\skills.txt").decode("latin-1").splitlines()
        head = lines[0].split("\t")
        for line in lines[1:]:
            row = dict(zip(head, line.split("\t")))
            if row.get("skill") == self.SKILL and row.get("srvdofunc") == self.SRVDOFUNC:
                return int(row["Id"])
        sys.exit(f"no {self.SKILL} row of srvdofunc {self.SRVDOFUNC} in Skills.txt")

    def walk(self, e):
        if e.arg(4) != self.CALLBACK:
            sys.exit(f"area walk with callback {e.arg(4):#x}, not FUN_{self.CALLBACK:08x}")
        self.taken = e.read(e.arg(5), 0x50)
        return 0

    def new_player(self):
        e = self.e
        self.player = e.alloc(0x200)
        e.w32(self.player, PLAYER)
        e.w32(self.player + 0xc, 1)
        e.call(0x626d40, self.player, 0, 0, 0, limit=100000)
        if not e.r32(self.player + 0x5c):
            sys.exit("FUN_00626d40 made no stat list")

    def at(self, frame):
        e = self.e
        e.w32(self.game + 0xa8, frame)
        e.call(0x627460, self.player, frame, limit=200000)

    def pulse(self, caster, level):
        e = self.e
        self.taken = None
        if e.call(self.DO, self.skill, level, ecx=self.game, edx=caster, limit=400000) != 1 or self.taken is None:
            sys.exit(f"FUN_{self.DO:08x} did not reach its area walk at level {level}")
        e.mu.mem_write(self.record, self.taken)
        e.w32(self.context, self.game)
        e.w32(self.context + 4, caster)
        e.w32(self.context + 0xc, self.record)
        e.call(self.CALLBACK, ecx=self.context, edx=self.player, limit=400000)

    def totals(self):
        e = self.e
        return [signed(e.call(0x625480, self.player, stat, 0, limit=100000)) for stat in self.STATS]

    def run(self, frame, levels):
        self.at(frame)
        for caster, level in zip(self.casters, levels):
            self.pulse(caster, level)
        now = self.totals()
        self.at(frame + 1)
        return now + self.totals()


def parse(line):
    field = line.split()
    if len(field) != 3 + SLOTS or not all(integer(f) for f in field):
        sys.exit(f"bad case: {line.strip()!r}")
    seq, frame, n, *levels = (int(f) for f in field)
    if not 0 <= n <= SLOTS or frame < 1 or (frame - 1) % PERIOD or not all(1 <= v <= 99 for v in levels[:n]):
        sys.exit(f"case out of range: {line.strip()!r}")
    return seq, frame, levels[:n]


def game(rig_type=None):
    rig = (rig_type or Rig)()
    seq_now, last = None, 0
    for line in sys.stdin:
        if not line.strip():
            continue
        seq, frame, levels = parse(line)
        if seq != seq_now:
            rig.new_player()
            seq_now = seq
        elif frame <= last:
            sys.exit(f"frames out of order: {line.strip()!r}")
        last = frame
        print(line.strip(), "|", *rig.run(frame, levels))


def integer(field):
    try:
        int(field)
    except ValueError:
        return False
    return True


def rows(path, width=6, fields=3 + SLOTS):
    out = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            if "|" not in line:
                sys.exit(f"malformed line in {path}: {line.strip()!r}")
            case, result = line.split("|", 1)
            case, result = case.split(), result.split()
            if len(case) != fields or len(result) != width or not all(integer(f) for f in case + result):
                sys.exit(f"malformed line in {path}: {line.strip()!r} ({fields} case fields and {width} results, integers)")
            out.append((case, [int(f) for f in result]))
    return out


def compare(game_path, d2d_path, width=6, fields=3 + SLOTS):
    game_rows, d2d_rows = rows(game_path, width, fields), rows(d2d_path, width, fields)
    if not game_rows or len(game_rows) != len(d2d_rows):
        sys.exit(f"empty or unequal: {len(game_rows)} game, {len(d2d_rows)} d2d (an empty file is not a pass)")
    differ = 0
    for (g_case, g_out), (d_case, d_out) in zip(game_rows, d2d_rows, strict=True):
        if g_case != d_case:
            sys.exit(f"cases out of step: game {' '.join(g_case)}, d2d {' '.join(d_case)}")
        if g_out != d_out:
            differ += 1
            if differ <= 20:
                print(f"DIFF {' '.join(g_case)}: game {' '.join(map(str, g_out))}, d2d {' '.join(map(str, d_out))}")
    print(f"{len(game_rows)} cases, {differ} differ")
    sys.exit(1 if differ else 0)


def main():
    a = sys.argv[1:]
    if not a or (a[0], len(a)) not in {("gen", 3), ("game", 1), ("compare", 3)}:
        sys.exit(USAGE)
    if a[0] == "gen":
        gen(int(a[1]), int(a[2]))
    elif a[0] == "game":
        game()
    else:
        compare(a[1], a[2])


if __name__ == "__main__":
    main()
