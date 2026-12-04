# SPDX-License-Identifier: GPL-3.0-or-later
"""Thorns' damage back on the striker, in game.exe as the oracle: its event function FUN_005d10c0 (the struck unit's
thorns_percent, stat 0x83), then the record through FUN_0057c1e0 on the striker.

    uv run python thorns_aura.py gen 100000 1 > cases.txt     # `striker hireling pct physical dr_pct dr_flat holder boss share`
    uv run python thorns_aura.py game < cases.txt > game.txt   # each case and `| applied physical total`
    ../../build/tests/test_thorns_aura --thorns-aura < cases.txt | grep ' | ' > d2d.txt
    uv run python thorns_aura.py compare game.txt d2d.txt      # `N cases, M differ`; exit 1 on a difference or a bad input

A case: the striker's unit type (0 a player, 1 a monster), whether FUN_0063ee90 calls it a hireling, the struck unit's
thorns_percent, the hit's physical (+8, 256ths, as FUN_0057c1e0 left it on the struck unit) and the striker's damage
reduction (stat 0x24 %, stat 0x22 flat), whether FUN_0063ee90 calls the Thorns holder a hireling, whether the striker
is a MonStats boss (FUN_0063e9f0) and the difficulty row's HireableBossDamagePercent (+0x38). FUN_005d10c0(ECX game, EDX striker; the struck unit, the hit) runs for real:
nothing at a percent of 0 or less; a player striker or a hireling takes (pct + 4) / 8 (0x5d10e3..0x5d1101), nothing
when that is 0; else a record with +8 = FUN_00483360(the hit's +8, pct, 100) (real), flags 0x4021, +0x60 0x8d, through
FUN_0057c6c0 on the striker (captured: `applied` 1). The captured record then runs through the real FUN_0057c1e0 (flat
reduction before the percent, FUN_0057bf80), as tools/emu/death_blast_thorns.py runs FUN_005bf670's, with its pair
share FUN_0057c060 real: a player struck by a hireling's record 17 %; a hireling's on a hireling 25 %, on a boss the
row's +0x38 (0x57c0db..0x57c101); else 100. The holder is always a monster with +0xc4 0 here, so its other 17 %
triggers (a player holder, flag 0x80000000, FUN_00451f30) and the prime evil branch are not generated. Each line: the
case, then whether a record was applied, its physical after the striker's reduction and its total (256ths, signed).
Hooked (inputs and side effects, not the claim): the stat getters FUN_00625480 / FUN_00625500, the hireling test
FUN_0063ee90 and the boss test FUN_0063e9f0 (the case's, per unit), the prime evil test FUN_0063edc0 (none),
FUN_0057c6c0 (captured, as death_blast_thorns.py does), FUN_0057cee0, and for FUN_0057c1e0 the difficulty row
FUN_00611d30 (the case's +0x38), the undead / demon / state tests and its events and logs.
"""
import random
import sys

import emu

USAGE = "usage: thorns_aura.py gen N SEED | game < CASES | compare GAME D2D"
THORNS_EVENT, REDUCE_RECORD = 0x5D10C0, 0x57C1E0
STAT_THORNS_PCT, STAT_DR_FLAT, STAT_DR_PCT = 0x83, 0x22, 0x24
FIELDS = 9


class Rig:
    def __init__(self):
        self.e = emu.Emu()
        e = self.e
        self.game, self.struck, self.striker = e.alloc(0x200), e.alloc(0x100), e.alloc(0x100)
        self.hit, self.record, self.diff_row = e.alloc(0x100), e.alloc(0x100), e.alloc(0x100)
        self.stats, self.hirelings, self.boss, self.captured = {}, {}, 0, None
        e.hook(0x611D30, lambda em: self.diff_row, 1)
        e.stub(0, {0x63E990: 1, 0x63E940: 1, 0x639DF0: 2, 0x5C0C30: 3, 0x5347D0: 7, 0x5347E0: 3, 0x57CEE0: 2})
        e.hook(0x63EE90, lambda em: self.hirelings.get(em.arg(0), 0), 1)
        e.hook(0x63E9F0, lambda em: self.boss if em.arg(1) == self.striker else 0, 2)
        e.hook(0x63EDC0, lambda em: 0, 1)
        e.hook(0x625480, self.stat, 3)
        e.hook(0x625500, self.stat, 3)
        e.hook(0x57C6C0, self.apply, 3)

    def stat(self, em):
        return self.stats.get((em.arg(0), em.arg(1)), 0) & 0xFFFFFFFF

    def apply(self, em):
        self.captured = (em.arg(0), em.mu.reg_read(emu.UC_X86_REG_EDX), bytes(em.mu.mem_read(em.arg(2), 0x70)))
        return 0

    def run(self, striker, hireling, pct, physical, dr_pct, dr_flat, holder, boss, share):
        e = self.e
        for addr, size in ((self.game, 0x200), (self.struck, 0x100), (self.striker, 0x100), (self.hit, 0x100), (self.diff_row, 0x100)):
            e.mu.mem_write(addr, bytes(size))
        e.view("unit", self.struck).type = 1
        e.view("unit", self.striker).type = striker
        e.w32(self.hit + 8, physical)
        self.hirelings = {self.striker: hireling, self.struck: holder}
        self.boss = boss
        e.w32(self.diff_row + 0x38, share)
        self.stats = {(self.struck, STAT_THORNS_PCT): pct, (self.striker, STAT_DR_PCT): dr_pct, (self.striker, STAT_DR_FLAT): dr_flat}
        self.captured = None
        e.call(THORNS_EVENT, self.struck, self.hit, ecx=self.game, edx=self.striker)
        if self.captured is None:
            return "0 0 0"
        victim, attacker, record = self.captured
        e.mu.mem_write(self.record, record)
        e.call(REDUCE_RECORD, victim, self.record, ecx=self.game, edx=attacker)
        view = e.view("damage", self.record)
        signed = lambda v: (v & 0xFFFFFFFF) - (1 << 32) if v & 0x80000000 else v & 0xFFFFFFFF
        return f"1 {signed(view.physical)} {signed(view.total)}"


def gen(count, seed):
    rng = random.Random(seed)
    for striker, hireling in ((1, 0), (1, 1), (0, 0)):
        for pct in (0, -5, 1, 3, 4, 12, 100, 300):
            for physical in (0, 255, 256, 10000, -300):
                for dr_pct, dr_flat in ((0, 0), (25, 0), (50, 3), (-50, 0), (100, 0)):
                    for holder, boss, share in ((0, 0, 100), (1, 0, 35), (1, 1, 35), (0, 1, 35), (1, 1, 100)):
                        print(striker, hireling, pct, physical, dr_pct, dr_flat, holder, boss, share)
    for _ in range(count):
        striker = rng.choice((1, 1, 1, 0))
        print(striker, rng.choice((0, 0, 1)) if striker == 1 else 0, rng.choice((rng.randint(0, 400), rng.randint(-20, 20), rng.randint(0, 0x7FFF))),
              rng.choice((rng.randint(0, 2000 << 8), rng.randint(-500, 500), rng.randint(0, 0x7FFFFFF))),
              rng.choice((0, 0, rng.randint(-100, 100), rng.randint(0, 50))), rng.choice((0, 0, rng.randint(0, 40))),
              rng.choice((0, 0, 1)), rng.choice((0, 1)), rng.choice((100, 35, 50, rng.randint(0, 200))))


def game():
    rig = Rig()
    for line in sys.stdin:
        field = line.split()
        if not field:
            continue
        print(line.strip(), "|", rig.run(*(int(f) for f in field[:FIELDS])))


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
            if len(case) != FIELDS or len(result) != 3 or not all(is_int(f) for f in case + result):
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
