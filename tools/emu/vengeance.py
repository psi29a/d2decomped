# SPDX-License-Identifier: GPL-3.0-or-later
"""Vengeance's elements in game.exe as the oracle: its start (srvstfunc 35, FUN_005cfe10), run on a hit.

    uv run python vengeance.py gen 100000 1 > cases.txt     # `weapon wield s21 s22 s23 s24 fire cold ltng m329 m330 m331 low high`
    uv run python vengeance.py game < cases.txt > game.txt   # each case and `| fire cold lightning low high`
    ../../build/tests/test_vengeance --vengeance < cases.txt | grep ' | ' > d2d.txt
    uv run python vengeance.py compare game.txt d2d.txt      # `N cases, M differ`; exit 1 on a difference or a bad input

A case: whether the unit has a weapon (FUN_00535bc0), its wield (FUN_0063d340: 2 two-handed), its stats 21..24
(mindamage, maxdamage, secondary_mindamage, secondary_maxdamage: FUN_00625480), what calc1..3 (+0x138 / +0x13c /
+0x140: fire, cold, lightning %) give, its masteries (stats 329 fire, 330 lightning, 331 cold) and its seed (+0x20 /
+0x24). FUN_005cfe10(ECX game, EDX unit; Vengeance, level 1) runs for real on a hit: after the physical (FUN_0057b420,
hooked) FUN_005cfd20 rolls its own base on the unit's seed, real: with a weapon stats 21 / 22 (23 / 24 when the wield
is 2), without one 21 at least 1 and 22 at least 2; both x 256, the low at least 0x100, the high above the low (else
low + 0x100), low + rand(high - low). Each element's % (with its mastery, MulDiv(pct, mastery, 100) on top when both
are non-zero) takes MulDiv(base, pct, 100) (FUN_00483360, real) into the record's fire (+0x10), cold (+0x24) and
lightning (+0x1c). Each line: the case, then those three fields (256ths) and the seed after.
Hooked (inputs and side effects, not the claim): the room FUN_00620250, the target FUN_00553540, the to-hit
FUN_006449f0, the hit test FUN_0057ec10 (a hit), the physical FUN_0057b420, the weapon FUN_00535bc0, the wield
FUN_0063d340, the stats FUN_00625480, the calcs FUN_00646ca0, the cold length FUN_00644f20, the overlay
FUN_006444a0 / FUN_00644560 and the hit's use FUN_0057dbf0 (its record read there).
"""
import random
import sys

USAGE = "usage: vengeance.py gen N SEED | game < CASES | compare GAME D2D"
VENGEANCE = 111
FIELDS = 13


def boot():
    import drlg
    return drlg.boot()


class Rig:
    def __init__(self, e):
        self.e = e
        self.game, self.unit = e.alloc(0x200), e.alloc(0x200)
        self.case, self.record = None, None
        tables = e.r32(0x744304)
        self.row = e.r32(tables + 0xB98) + VENGEANCE * 0x23C
        for k, offset in enumerate((0x138, 0x13C, 0x140)):
            e.w32(self.row + offset, 0x7001 + k)                      # markers the calc hook reads back
        hooks = ((0x620250, lambda e: 1, 1), (0x553540, lambda e: self.game + 0x100, 2), (0x6449F0, lambda e: 0, 4),
                 (0x57EC10, lambda e: 1, 2), (0x57B420, lambda e: 0x1234, 6), (0x535BC0, lambda e: self.case["weapon"], 0),
                 (0x63D340, lambda e: self.case["wield"] & 0xFFFFFFFF, 2), (0x625480, self.stat, 3), (0x646CA0, self.calc, 4),
                 (0x644F20, lambda e: 0, 4), (0x6444A0, lambda e: 0, 1), (0x644560, lambda e: 0, 2), (0x57DBF0, self.use, 3))
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def stat(self, e):
        return self.case["stats"].get(e.arg(1), 0) & 0xFFFFFFFF if e.arg(0) == self.unit else 0

    def calc(self, e):
        return self.case["pct"][e.arg(1) - 0x7001] & 0xFFFFFFFF if 0x7001 <= e.arg(1) <= 0x7003 else 0

    def use(self, e):
        self.record = bytes(self.e.mu.mem_read(e.arg(1), 0x70))
        return 0

    def run(self, field):
        e = self.e
        weapon, wield, s21, s22, s23, s24, fire, cold, ltng, m329, m330, m331, low, high = field
        self.case = {"weapon": weapon, "wield": wield, "pct": (fire, cold, ltng),
                     "stats": {21: s21, 22: s22, 23: s23, 24: s24, 329: m329, 330: m330, 331: m331}}
        e.mu.mem_write(self.unit, bytes(0x200))
        e.w32(self.unit + 0x20, low & 0xFFFFFFFF)
        e.w32(self.unit + 0x24, high & 0xFFFFFFFF)
        self.record = None
        e.call(0x5CFE10, VENGEANCE, 1, ecx=self.game, edx=self.unit)
        signed = lambda v: v - (1 << 32) if v & 0x80000000 else v
        word = lambda at: signed(int.from_bytes(self.record[at:at + 4], "little"))
        return f"{word(0x10)} {word(0x24)} {word(0x1C)} {e.r32(self.unit + 0x20)} {e.r32(self.unit + 0x24)}"


def gen(count, seed):
    rng = random.Random(seed)
    for weapon in (0, 1):
        for wield in (1, 2, -1):
            for s21, s22, s23, s24 in ((0, 0, 0, 0), (3, 7, 10, 30), (12, 12, 40, 40), (20, 5, 1, 1), (-4, 1, 0, -2), (2, 3, 5, 9)):
                for fire, cold, ltng in ((0, 0, 0), (70, 70, 70), (243, 0, 1), (-30, 100, 0)):
                    for m329, m330, m331 in ((0, 0, 0), (15, 5, 20), (-10, 0, 100)):
                        print(weapon, wield, s21, s22, s23, s24, fire, cold, ltng, m329, m330, m331, rng.getrandbits(32), 666)
    for _ in range(count):
        s21 = rng.choice((rng.randint(0, 60), rng.randint(0, 400), rng.randint(-20, 20)))
        s22 = rng.choice((s21 + rng.randint(0, 200), rng.randint(0, 600), rng.randint(-20, 20)))
        s23 = rng.choice((rng.randint(0, 100), rng.randint(0, 800), rng.randint(-20, 20)))
        s24 = rng.choice((s23 + rng.randint(0, 300), rng.randint(0, 900), rng.randint(-20, 20)))
        pct = lambda: rng.choice((0, rng.randint(0, 400), rng.randint(-100, 1000)))
        mastery = lambda: rng.choice((0, 0, rng.randint(1, 50), rng.randint(-100, 300)))
        print(rng.randint(0, 1), rng.choice((1, 2, -1)), s21, s22, s23, s24, pct(), pct(), pct(), mastery(), mastery(), mastery(),
              rng.getrandbits(32), rng.choice((666, rng.getrandbits(32))))


def game():
    rig = Rig(boot())
    for line in sys.stdin:
        field = line.split()
        if not field:
            continue
        print(line.strip(), "|", rig.run([int(f) for f in field[:FIELDS + 1]]))


def is_int(token):
    try:
        int(token)
    except ValueError:
        return False
    return True


def rows(path):
    out = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            if "|" not in line:
                sys.exit(f"malformed line in {path}: {line.strip()!r}")
            case, result = line.split("|", 1)
            case, result = case.split(), result.split()
            if len(case) != FIELDS + 1 or len(result) != 5 or not all(is_int(f) for f in case + result):
                sys.exit(f"malformed row in {path}: {line.strip()!r}")
            out.append((case, result))
    return out


def compare(game_path, d2d_path):
    game_rows, d2d_rows = rows(game_path), rows(d2d_path)
    if not game_rows or len(game_rows) != len(d2d_rows):
        sys.exit(f"empty or unequal: {len(game_rows)} game, {len(d2d_rows)} d2d (an empty file is not a pass)")
    differ = 0
    for (g_case, g), (d_case, d) in zip(game_rows, d2d_rows, strict=True):
        if g_case != d_case:
            sys.exit(f"cases out of step: {g_case} vs {d_case}")
        if g != d:
            if differ < 10:
                print("differ:", " ".join(g_case), "| game", " ".join(g), "| d2d", " ".join(d))
            differ += 1
    print(f"{len(game_rows)} cases, {differ} differ")
    return 1 if differ else 0


def main():
    if len(sys.argv) >= 4 and sys.argv[1] == "gen":
        gen(int(sys.argv[2]), int(sys.argv[3]))
    elif len(sys.argv) == 2 and sys.argv[1] == "game":
        game()
    elif len(sys.argv) == 4 and sys.argv[1] == "compare":
        sys.exit(compare(sys.argv[2], sys.argv[3]))
    else:
        sys.exit(USAGE)


if __name__ == "__main__":
    main()
