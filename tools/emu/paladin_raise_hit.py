# SPDX-License-Identifier: GPL-3.0-or-later
"""A Paladin who raises a skeleton or revives a monster hits himself, in game.exe as the oracle: FUN_005c2ff0, which
Raise's do (FUN_005c4b00, 0x5c4b3a: once the corpse passes FUN_00645510) and Revive's (FUN_005c56c0, 0x5c5751: once it
passes FUN_005c3300) call with the caster.

    uv run python paladin_raise_hit.py gen 50000 1 > cases.txt     # `type class max_life`
    uv run python paladin_raise_hit.py game < cases.txt > game.txt  # each case and `| applied reduce physical total`
    ../../build/tests/test_paladin_raise_hit --paladin-raise-hit < cases.txt | grep ' | ' > d2d.txt
    uv run python paladin_raise_hit.py compare game.txt d2d.txt     # `N cases, M differ`; exit 1 on a difference or a bad input

A case: the caster's unit type (0 a player), its class (+4; 3 the Paladin) and its max life (FUN_00625d10, 256ths).
FUN_005c2ff0(ECX game, EDX caster; skill, level) runs for real: only a player Paladin (0x5c3000..0x5c3009); its record
has flags | 0x1000, +4 | 4 (a get-hit), +8 = +0x4c = max life / 8 toward zero (cdq, and 7, sar 3), handed to
FUN_0057c6c0(game, caster; caster, 0, record) (0x5c3039..0x5c304c), then FUN_0057cee0. Each line: the case, then
whether FUN_0057c6c0 was called, its reduce argument (0: FUN_0057c6c0 skips FUN_0057c1e0 at 0x57c793, so no
reduction), the record's +8 and +0x4c (256ths, signed). Not run here, read: FUN_0057c6c0 takes nothing in a town room
for a player's record (0x57c709..0x57c732), else life -= +0x4c (0x57c852).
Hooked (inputs and side effects, not the claim): the max life FUN_00625d10, FUN_0057c6c0 (captured) and FUN_0057cee0.
"""
import random
import sys

import emu

USAGE = "usage: paladin_raise_hit.py gen N SEED | game < CASES | compare GAME D2D"
RAISE_HIT = 0x5C2FF0
FIELDS = 3


class Rig:
    def __init__(self):
        self.e = e = emu.Emu()
        self.game, self.caster = e.alloc(0x200), e.alloc(0x100)
        self.max_life, self.captured = 0, None
        e.hook(0x625D10, lambda em: self.max_life & 0xFFFFFFFF, 1)
        e.hook(0x57C6C0, self.apply, 3)
        e.stub(0, {0x57CEE0: 2})

    def apply(self, em):
        self.captured = (em.arg(0), em.mu.reg_read(emu.UC_X86_REG_EDX), em.arg(1), bytes(em.mu.mem_read(em.arg(2), 0x70)))
        return 0

    def run(self, unit_type, cls, max_life):
        e = self.e
        for addr, size in ((self.game, 0x200), (self.caster, 0x100)):
            e.mu.mem_write(addr, bytes(size))
        e.w32(self.caster, unit_type)
        e.w32(self.caster + 4, cls)
        self.max_life = max_life
        self.captured = None
        e.call(RAISE_HIT, 70, 1, ecx=self.game, edx=self.caster)
        if self.captured is None:
            return "0 0 0 0"
        victim, attacker, reduce, record = self.captured
        if victim != self.caster or attacker != self.caster:
            sys.exit(f"FUN_0057c6c0 on another unit: {victim:#x} {attacker:#x}")
        word = lambda at: int.from_bytes(record[at:at + 4], "little", signed=True)
        return f"1 {reduce} {word(8)} {word(0x4C)}"


def gen(count, seed):
    rng = random.Random(seed)
    for unit_type in (0, 1):
        for cls in range(7):
            for max_life in (0, 7, 8, 9, 256, 2000 << 8, -9, -8, 100 << 8):
                print(unit_type, cls, max_life)
    for _ in range(count):
        print(rng.choice((0, 0, 0, 1)), rng.choice((3, 3, 3, rng.randrange(7))),
              rng.choice((rng.randint(1, 5000 << 8), rng.randint(0, 300), rng.randint(-300, 300), rng.randint(-(1 << 30), 1 << 30))))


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
            if len(case) != FIELDS or len(result) != 4 or not all(is_int(f) for f in case + result):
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
