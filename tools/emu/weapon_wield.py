# SPDX-License-Identifier: GPL-3.0-or-later
"""How a unit wields what's in its hands, in game.exe as the oracle: FUN_0063d340 (2: two-handed, so FUN_0057b420 and
Vengeance's FUN_005cfd20 take stats 23 / 24, not 21 / 22).

    uv run python weapon_wield.py gen 20000 1 > cases.txt     # `unit class first second` (Items ids, -1 none)
    uv run python weapon_wield.py game < cases.txt > game.txt  # each case and `| wield`
    D2_MPQ_DIR=... D2_PATCH_INSTALLER=... ../../build/tests/test_weapon_wield --weapon-wield < cases.txt | grep ' | ' > d2d.txt
    uv run python weapon_wield.py compare game.txt d2d.txt     # `N cases, M differ`; exit 1 on a difference or a bad input

A case: the unit's type (0 a player, 1 a monster) and class, and the two hand slots' items by their Items.txt id
(weapons, armor, misc in that order; -1 empty). FUN_0063d340(unit, its inventory) runs for real down to the Items
rows (FUN_006335f0, the table at 0x96ca5c): with both hands full, 1 when FUN_0062a1e0 (a Barbarian, unit type 0 class
4, and the item's Items +0x13d, 1or2handed) holds for either, else 2 when FUN_006289c0 (an item, its Items +0x11c,
2handed) does for either, else -1; with one, 2 when it's 2handed, else FUN_0062a1e0's 2, else -1; with none, -1.
Hooked (the inputs, not the claim): the inventory's body-location page FUN_0063add0, which hands back the two slots
(+0x14 and +0x10 of its +0xc).
"""
import random
import sys

USAGE = "usage: weapon_wield.py gen N SEED | game < CASES | compare GAME D2D"
ITEMS_COUNT, ITEMS = 0x96CA58, 0x96CA5C
ROW = 0x1A8


def boot():
    import drlg
    return drlg.boot()


class Rig:
    def __init__(self, e):
        self.e = e
        self.unit, self.inventory, self.page, self.body = e.alloc(0x100), e.alloc(0x40), e.alloc(0x20), e.alloc(0x20)
        self.items = (e.alloc(0x20), e.alloc(0x20))
        e.w32(self.inventory, 0x1020304)
        e.w32(self.page + 0xC, self.body)
        e.hook(0x63ADD0, lambda e: self.page, 1)

    def count(self):
        return self.e.r32(ITEMS_COUNT)

    def flags(self, item_id):
        row = self.e.r32(ITEMS) + item_id * ROW
        return self.e.mu.mem_read(row + 0x11C, 1)[0], self.e.mu.mem_read(row + 0x13D, 1)[0]

    def run(self, unit_type, cls, first, second):
        e = self.e
        e.w32(self.unit, unit_type)
        e.w32(self.unit + 4, cls)
        e.w32(self.unit + 0x60, self.inventory)
        for slot, item, item_id in ((0x14, self.items[0], first), (0x10, self.items[1], second)):
            e.w32(item, 4)
            e.w32(item + 4, item_id)
            e.w32(self.body + slot, item if item_id >= 0 else 0)
        wield = e.call(0x63D340, self.unit, self.inventory)
        return str(wield - (1 << 32) if wield & 0x80000000 else wield)


def gen(count, seed):
    rig = Rig(boot())
    rng = random.Random(seed)
    total = rig.count()
    two = [k for k in range(total) if rig.flags(k)[0]]
    either = [k for k in range(total) if rig.flags(k)[1]]
    pick = lambda: rng.choice((-1, rng.randrange(total), rng.choice(two), rng.choice(either), rng.randrange(total)))
    for unit_type in (0, 1):
        for cls in range(7):
            for first, second in ((-1, -1), (either[0], -1), (-1, either[0]), (either[0], 0), (two[0], -1), (two[0], 0), (0, -1), (0, 0)):
                print(unit_type, cls, first, second)
    for _ in range(count):
        print(rng.choice((0, 0, 1)), rng.choice((4, 4, 3, rng.randrange(7))), pick(), pick())


def game():
    rig = Rig(boot())
    for line in sys.stdin:
        field = line.split()
        if not field:
            continue
        print(line.strip(), "|", rig.run(*(int(f) for f in field[:4])))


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
            if len(case) != 4 or len(result) != 1 or not all(is_int(f) for f in case + result):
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
