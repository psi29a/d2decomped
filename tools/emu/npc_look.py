# SPDX-License-Identifier: GPL-3.0-or-later
"""A standing NPC's look at the local player: FUN_004b13a0's look block, run by game.exe's own code.

    uv run python npc_look.py [--mutation-check]

FUN_004b13a0 (ECX the client monster) runs for real with its neighbours hooked: the state test (FUN_00639df0: 0),
the frame record (FUN_004af400: a block with +0 and +8 zero), the mode-1 path block skipped (FUN_004ae080: 1), the
MonStats row (FUN_00451f80: a fake one, +0xd scripted), MonStats2 critter (FUN_004638a0: scripted), the unit
flag test (FUN_00451f30, mask 0x200: scripted), the local player (FUN_00463dd0), the distance (FUN_00641530),
the player's x / y (FUN_0045adf0 / FUN_0045ae20) and the aim (FUN_00649ef0: recorded); the draw (FUN_0045c390)
runs for real on the unit's seed (+0x20). The rest of the step is hooked to nothing. The claim (ai.cpp's
npc_patrol look): with MonStats +0xd & 2, no critter, mode 1, flag 0x200 clear, class not 0x219..0x21b, a local
player within 7 and a path, rand(100) < 10 on the seed aims the path at the player (x, y, flag 0); the draw is
made only once the gates before it pass.

`--mutation-check` breaks the model one defect at a time and requires each to differ.
"""
import argparse
import random
import sys

import emu

ENTRY = 0x4B13A0
MASK = 0xFFFFFFFF
MUTATIONS = ("no-interact", "critter-ignored", "any-mode", "within-8", "chance-11", "draw-always", "class-kept")


def rand(seed, bound):
    """FUN_0045c390 on a {low, high} seed."""
    product = seed[0] * 0x6AC690C5 + seed[1]
    seed[0], seed[1] = product & MASK, (product >> 32) & MASK
    return seed[0] % bound


def model(case, mutation=None):
    """(the aim's (x, y, flag) or None, the seed after)."""
    flags, critter, mode, flag200, cls, player, dist, seed, path = case
    seed = list(seed)
    if mutation == "draw-always":
        rand(seed, 100)
    gates = ((flags & 2) or mutation == "no-interact") and (not critter or mutation == "critter-ignored") \
        and (mode == 1 or mutation == "any-mode") and not flag200 and (cls not in (0x219, 0x21A, 0x21B) or mutation == "class-kept") \
        and player and dist < (8 if mutation == "within-8" else 7)
    if not gates:
        return None, tuple(seed)
    if mutation != "draw-always":
        drawn = rand(seed, 100)
    else:
        drawn = seed[0] % 100
    if drawn < (11 if mutation == "chance-11" else 10) and path:
        return (1111, 2222, 0), tuple(seed)
    return None, tuple(seed)


class Rig:
    def __init__(self):
        self.e = m = emu.Emu()
        self.unit = m.alloc(0x100)
        self.frame = m.alloc(0x20)
        self.row = m.alloc(0x40)
        self.player = m.alloc(0x40)
        self.case, self.aims = None, []
        m.hook(0x639DF0, lambda _: 0, 2)
        m.hook(0x4AF400, lambda _: self.frame, 0)
        m.hook(0x4AE080, lambda _: 1, 0)
        m.hook(0x451F80, lambda _: self.row, 0)
        m.hook(0x4638A0, lambda _: int(self.case[1]), 0)
        m.hook(0x451F30, lambda cur: int(self.case[3]) if cur.mu.reg_read(emu.UC_X86_REG_EDX) == 0x200 else 0, 0)
        m.hook(0x463DD0, lambda _: self.player if self.case[5] else 0, 0)
        m.hook(0x641530, lambda _: self.case[6], 2)
        m.hook(0x45ADF0, lambda _: 1111, 0)
        m.hook(0x45AE20, lambda _: 2222, 0)
        m.hook(0x649EF0, self._aim, 4)
        for address, words in ((0x464820, 0), (0x4AF4C0, 0), (0x4807C0, 0), (0x648BF0, 1), (0x649210, 1), (0x4B1280, 0), (0x6217C0, 1),
                               (0x4AF2E0, 0), (0x4ADE60, 0), (0x648640, 1), (0x4AF6A0, 0), (0x466730, 3), (0x63A340, 1), (0x4C72F0, 0),
                               (0x4CB460, 0), (0x4CAF60, 0)):
            m.hook(address, lambda _: 0, words)

    def _aim(self, cur):
        self.aims.append((cur.arg(1), cur.arg(2), cur.arg(3)))
        return 0

    def run(self, case):
        flags, critter, mode, flag200, cls, player, dist, seed, path = case
        m = self.e
        self.case, self.aims = case, []
        m.w32(self.unit, 1)
        m.w32(self.unit + 4, cls)
        m.w32(self.unit + 0x10, mode)
        m.w32(self.unit + 0x20, seed[0])
        m.w32(self.unit + 0x24, seed[1])
        m.w32(self.unit + 0x2C, 0x5000 if path else 0)
        m.mu.mem_write(self.frame, bytes(0x20))
        m.mu.mem_write(self.row + 0xD, bytes([flags]))
        m.call(ENTRY, ecx=self.unit)
        return (self.aims[0] if self.aims else None), (m.r32(self.unit + 0x20), m.r32(self.unit + 0x24))


def cases(count, seed):
    rng = random.Random(seed)
    for _ in range(count):
        yield (rng.choice((2, 2, 2, 0, 0xFF, 0xFD)), rng.random() < 0.15, rng.choice((1, 1, 1, 0, 2, 3)), rng.random() < 0.15,
               rng.choice((0x96, 0x9a, 0x219, 0x21A, 0x21B, 0x20E)), rng.random() < 0.9, rng.choice((0, 3, 6, 7, 8, 20)),
               (rng.getrandbits(32), rng.getrandbits(32)), rng.random() < 0.9)


def check(rig, mutation=None):
    return [(case, got) for case in cases(3000, 1) if (got := rig.run(case)) != model(case, mutation)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    rig = Rig()
    wrong = check(rig)
    if wrong:
        for case, got in wrong[:6]:
            print(f"differ {case}: game.exe {got}, model {model(case)}")
        sys.exit(f"{len(wrong)} cases differ")
    print("ok: 3000 FUN_004b13a0 look cases, no difference")
    if args.mutation_check:
        for name in MUTATIONS:
            if not check(rig, name):
                sys.exit(f"mutation {name} was not caught")
            print(f"mutation {name}: failed as required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
