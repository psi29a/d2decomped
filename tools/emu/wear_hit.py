# SPDX-License-Identifier: GPL-3.0-or-later
"""game.exe's wear of one item on a hit (FUN_00559e30) as the oracle.

    uv run python wear_hit.py [--emit] [--mutation-check]

`--emit` prints tests/game/wear_hit_cases.inc (replayed against d2d's Fight::wear by
test_wear_hit). `--mutation-check` patches the function and requires a different answer.
ECX is the game (+0x70 expansion), EDX the player (seed +0x20), the stack the item (type 4,
class +4, data +0x14: flags +0x18, version +0x30). The type tests, FUN_00629930, FUN_0062ba80,
FUN_0062a670 and FUN_006295b0 run game.exe's own code. Hooked: the stat getters
(FUN_00625480; FUN_00625e00 the max durability) and setter (FUN_00627260), which answer and
record the case's durability / quantity / indestructible; the break (FUN_0055f850, marks it
broken at 0), the replenish timer (FUN_00558530), the out-of-ammo pass (FUN_00580310) and the
two packet calls (FUN_005531c0 / FUN_0053d130), which do nothing.
The cases are unbroken items: which items a hit picks (FUN_0057d3d0) is not this function's.
"""
# gaps-runs: 0x559e30 0x629930 0x62ba80 0x62a670 0x6295b0 0x629bb0
import random
import sys

import skill_tips

STAT_QTY, STAT_DUR, STAT_MAXDUR, STAT_INDESTRUCTIBLE = 0x46, 0x48, 0x49, 0x98
CASES = 3000


class Game:
    """game.exe booted, with a fake player and item."""
    def __init__(self):
        """Boot game.exe with its data tables and build the fake units."""
        self.e = e = skill_tips.boot()
        self.items = []
        for c in range(e.r32(0x96ca58)):
            record = e.call(0x6335f0, c)
            self.items.append((c, e.read(record + 0x80, 4).decode("latin1").strip("\0 "), record))
        self.game, self.player, self.item, self.data = (e.alloc(0x100) for _ in range(4))
        e.w32(self.item, 4)
        e.w32(self.item + 0x14, self.data)
        self.stats, self.max, self.broke = {}, 0, False
        e.hook(0x625480, lambda e: self.stats.get(e.arg(1), 0), 3)
        e.hook(0x625e00, lambda e: self.max, 1)
        e.hook(0x627260, self.set_stat, 4)
        e.hook(0x55f850, self.break_item, 1)
        e.hook(0x558530, lambda e: 0, 0)
        e.hook(0x580310, lambda e: 0, 0)
        e.hook(0x5531c0, lambda e: 0, 1)
        e.hook(0x53d130, lambda e: 0, 4)
        # The pool: every armour and weapon with a durability or a nodurability byte, by kind.
        self.pool = []
        for c, code, _ in self.items:
            e.w32(self.item + 4, c)
            armor, weapon = e.call(0x629bb0, self.item, 0x32), e.call(0x629bb0, self.item, 0x2d)
            if armor or weapon or code in ("hp1", "key"): self.pool.append((c, code))

    def set_stat(self, e):
        """FUN_00627260: record the stat set."""
        self.stats[e.arg(1)] = e.arg(2)
        return 1

    def break_item(self, e):
        """Stands for FUN_0055f850: broken, at durability 0."""
        self.broke = True
        self.stats[STAT_DUR] = 0
        return 0

    def wear(self, c, durability, maximum, quantity, indestructible, expansion, version, seed):
        """(durability, quantity, broke, seed low, seed high) after one call."""
        e = self.e
        e.w32(self.item + 4, c)
        e.w32(self.data + 0x18, 0x10)
        e.mu.mem_write(self.data + 0x30, version.to_bytes(2, "little"))
        e.w32(self.game + 0x70, expansion)
        e.w32(self.player + 0x20, seed)
        e.w32(self.player + 0x24, 666)
        self.stats = {STAT_DUR: durability, STAT_MAXDUR: maximum, STAT_QTY: quantity, STAT_INDESTRUCTIBLE: indestructible}
        self.max, self.broke = maximum, False
        e.call(0x559e30, self.item, ecx=self.game, edx=self.player)
        return self.stats[STAT_DUR], self.stats[STAT_QTY], int(self.broke), e.r32(self.player + 0x20), e.r32(self.player + 0x24)

    def cases(self, count=CASES):
        """Every item of the pool once, then a seeded sample around the thresholds."""
        rnd = random.Random(20270101)
        stacks = [(c, code) for c, code in self.pool if self.e.read(self.e.call(0x6335f0, c) + 0x132, 1)[0]]
        for i in range(count):
            c, code = self.pool[i] if i < len(self.pool) else rnd.choice(stacks if i % 3 == 0 else self.pool)
            stack = (c, code) in stacks
            maximum = rnd.choice((0, 1, 2, 12, 40, 250))
            durability = rnd.choice((1, 2, max(maximum - 1, 1), max(maximum, 1), maximum + 3))
            quantity = rnd.choice((1, 2, 3, 30)) if stack else 0
            indestructible = int(rnd.random() < 0.08)
            expansion = int(rnd.random() < 0.6)
            version = 101 if expansion else rnd.choice((0, 101))
            # Half the seeds are ones whose first draw is under 10.
            seed = rnd.getrandbits(32)
            while i % 2 == 0 and ((seed * 0x6ac690c5 + 666) & 0xffffffff) % 100 >= 10: seed = rnd.getrandbits(32)
            given = (durability, maximum, quantity, indestructible, expansion, version, seed)
            yield (code,) + given + self.wear(c, *given)


def emit(game):
    """Print the C++ case table the test replays."""
    print("// Generated by tools/emu/wear_hit.py --emit (stock game.exe 1.14d). Do not edit.")
    print("// The item and game before FUN_00559e30, then durability, quantity, broke and the player's seed after.")
    print("struct WearCase { const char* code; int durability, maximum, quantity, indestructible, expansion, version; std::uint32_t seed; int after, left, broke; std::uint32_t low, high; };")
    print("inline constexpr WearCase kWearCases[] = {")
    for code, durability, maximum, quantity, indestructible, expansion, version, seed, after, left, broke, low, high in game.cases():
        print(f"    {{ \"{code}\", {durability}, {maximum}, {quantity}, {indestructible}, {expansion}, {version}, {seed}u, {after}, {left}, {broke}, {low}u, {high}u }},")
    print("};")


# name, address, expected bytes, patched bytes.
MUTANTS = (
    ("armour and throwables wear at 4%", 0x559e94, b"\x0a", b"\x04"),
    ("a classic throwable wears", 0x559e8b, b"\x0f\x84", b"\x90\xe9"),
    ("a last one is taken off too", 0x559f66, b"\x01", b"\x00"),
    ("armour never breaks", 0x559f19, b"\x75", b"\xeb"),
)


def mutation_check():
    """Patch game.exe one way at a time and require a different answer."""
    game = Game()
    base = list(game.cases(1500))
    for name, address, old, new in MUTANTS:
        if game.e.read(address, len(old)) != old: raise SystemExit(f"{name}: unexpected bytes at {address:x}")
        game.e.mu.mem_write(address, new)
        game.e.mu.ctl_remove_cache(address - 16, address + 16)
        caught = list(game.cases(1500)) != base
        game.e.mu.mem_write(address, old)
        game.e.mu.ctl_remove_cache(address - 16, address + 16)
        if not caught: raise SystemExit(f"mutant survived: {name}")
        print(f"caught: {name}")


def main():
    """Run the cases, or --emit / --mutation-check."""
    if "--mutation-check" in sys.argv: return mutation_check()
    game = Game()
    if "--emit" in sys.argv: return emit(game)
    rows = list(game.cases())
    print(f"ok: {len(rows)} cases, {sum(r[-3] for r in rows)} breaks, {len(game.pool)} items in the pool")


if __name__ == "__main__":
    main()
