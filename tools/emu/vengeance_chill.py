# SPDX-License-Identifier: GPL-3.0-or-later
"""A melee record's cold length after the gear, in game.exe as the oracle: FUN_0057b7d0 run whole on a record that
already holds Vengeance's share and ELen (FUN_005cfe10 writes +0x24 and +0x30 before FUN_0057dbf0 calls it).

    uv run python vengeance_chill.py gen 20000 1 > cases.txt     # `share elen cold_min cold_max cold_len srcdam`
    uv run python vengeance_chill.py game < cases.txt > game.txt  # each case and `| length`
    ../../build/tests/test_vengeance --vengeance-chill < cases.txt | grep ' | ' > d2d.txt
    uv run python vengeance_chill.py compare game.txt d2d.txt     # `N cases, M differ`; exit 1 on a difference or a bad input

A case: the record's cold (+0x24, 256ths: the share) and length (+0x30: ELen), the attacker's gear cold (stats 0x36 /
0x37, the same, so no draw decides it) and cold length (0x38), and the SrcDam byte FUN_0057dbf0 passes: 128, as
Vengeance's start passes 0x80 (0x5d001f; another SrcDam scales the record's fields first). FUN_0057b7d0
(ECX game, EDX attacker; the target, the record, 0, SrcDam) runs for real down to FUN_0057a8e0 (the gear's cold into
+0x24): when +0x24 is then over 0 it adds stat 0x38 x SrcDam / 128 (cdq, and 0x7f, sar 7: toward zero) to +0x30
(0x57bbf1..0x57bc0d). Each line: the case, then +0x30 after it.
Hooked (inputs and side effects, not the claim): the stat getters FUN_00625480 / FUN_00625500 (the case's, the rest
0), the setter FUN_00627260, the alignment FUN_006259b0, the demon / undead / hireling tests, the weapon FUN_00535bc0
(none), FUN_00535d10, the masteries FUN_00645830 (0), the physical FUN_0057b420 (0) and the event FUN_005c0c30.
"""
import random
import sys

import emu

USAGE = "usage: vengeance_chill.py gen N SEED | game < CASES | compare GAME D2D"
MELEE = 0x57B7D0
FIELDS = 6


class Rig:
    def __init__(self):
        self.e = e = emu.Emu()
        self.unit, self.target, self.record = e.alloc(0x200), e.alloc(0x200), e.alloc(0x200)
        e.w32(self.target, 1)
        e.w32(self.target + 4, 0xFFFFFFFF)
        self.stats = {}
        stat = lambda em: self.stats.get(em.arg(1), 0) & 0xFFFFFFFF if em.arg(0) == self.unit else 0
        hooks = {0x625480: (stat, 3), 0x625500: (stat, 3), 0x627260: (lambda em: 0, 4), 0x6259B0: (lambda em: 0, 1),
                 0x63E940: (lambda em: 0, 1), 0x63E990: (lambda em: 0, 1), 0x63EE90: (lambda em: 0, 1),
                 0x535BC0: (lambda em: 0, 0), 0x645830: (lambda em: 0, 4), 0x57B420: (lambda em: 0, 6),
                 0x5C0C30: (lambda em: 0, 3)}
        for addr, (fn, nstack) in hooks.items():
            e.hook(addr, fn, nstack)
        e.stub(0, {0x535D10: 0})

    def run(self, share, elen, cold_min, cold_max, cold_len, srcdam):
        e = self.e
        e.mu.mem_write(self.unit, bytes(0x200))
        e.w32(self.unit + 0x20, 0x1234567)
        e.w32(self.unit + 0x24, 666)
        e.mu.mem_write(self.record, bytes(0x200))
        e.w32(self.record, 1)
        e.w32(self.record + 0x24, share)
        e.w32(self.record + 0x30, elen)
        self.stats = {0x36: cold_min, 0x37: cold_max, 0x38: cold_len}
        e.call(MELEE, self.target, self.record, 0, srcdam, ecx=0, edx=self.unit, limit=400000)
        value = e.r32(self.record + 0x30)
        return str(value - (1 << 32) if value & 0x80000000 else value)


def gen(count, seed):
    rng = random.Random(seed)
    for share in (0, 1, 255, 2560, -300):
        for cold in (0, 3):
            for cold_len in (0, 30, -7, 255):
                print(share, 40, cold, cold, cold_len, 128)
    for _ in range(count):
        cold = rng.choice((0, 0, rng.randint(1, 50), rng.randint(-5, 5)))
        print(rng.choice((0, 0, rng.randint(1, 40000), rng.randint(-500, 500))), rng.choice((0, rng.randint(1, 200), rng.randint(-50, 50))),
              cold, cold, rng.choice((0, rng.randint(1, 300), rng.randint(-100, 100))), 128)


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
            if len(case) != FIELDS or len(result) != 1 or not all(is_int(f) for f in case + result):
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
