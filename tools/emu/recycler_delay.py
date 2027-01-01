# SPDX-License-Identifier: GPL-3.0-or-later
"""The recycler delay's client do 51, FUN_004d5dd0, run by game.exe's own code.

    uv run python recycler_delay.py [--mutation-check]

FUN_004d5dd0 (ECX the client missile) runs for real on a fake Missiles.txt row (0x744304 +0xb64,
0x1a4 bytes: CltSubMissile1 +0x1e, CltSubMissile2 +0x20, ProgSound +0x34, CltParam1..4 +0x58..+0x64)
with its seed (missile +0x20, FUN_0045c390 real). Hooked: the age (FUN_0064a3b0), the position
(FUN_0045adf0 / FUN_0045ae20), the unit (FUN_004639d0), the skill and level (FUN_0064a280 /
FUN_0064a210), the maker (FUN_004cd540: its record recorded: flags, row, x, y), the sound
(FUN_004b9a00: recorded), the ordinary step (FUN_004d30c0). The claim (rules d2d ports in
client/missiles.cpp's do 51): at age CltParam1 a 0x2001 of CltSubMissile1 at the spot, then
CltParam3 more at spot - CltParam4 + rand(2 CltParam4 + 1), x then y; at age CltParam2, with a
unit, its +0xc8 |= 0x40000 and a 0x2000 of CltSubMissile2, then ProgSound when that is over 0.

`--mutation-check` breaks the model one defect at a time and requires each to differ.
"""
import argparse
import random
import sys

import emu

ENTRY = 0x4D5DD0
MASK = 0xFFFFFFFF
MUTATIONS = ("y-first", "inclusive", "no-flag", "sound-always", "age-off-by-one")


def rand(seed, bound):
    """FUN_0045c390 / FUN_0045c3e0 on a {low, high} seed."""
    if bound < 1:
        return 0
    product = seed[0] * 0x6AC690C5 + seed[1]
    seed[0], seed[1] = product & MASK, (product >> 32) & MASK
    return seed[0] % bound


def model(case, mutation=None):
    """(made [(flags, row, x, y)], sounds [row], flag set) as d2d ports do 51."""
    age, x, y, sub1, sub2, sound, p1, p2, p3, p4, seed, has_unit = case
    seed = list(seed)
    made, sounds, flag = [], [], False
    hit1 = age == (p1 + 1 if mutation == "age-off-by-one" else p1)
    if sub1 >= 0 and hit1:
        made.append((0x2001, sub1, x, y))
        bound = 2 * p4 + (2 if mutation == "inclusive" else 1)
        for _ in range(p3):
            first, second = rand(seed, bound), rand(seed, bound)
            if mutation == "y-first":
                first, second = second, first
            made.append((0x2001, sub1, x - p4 + first, y - p4 + second))
    if sub2 >= 0 and age == p2 and has_unit:
        flag = mutation != "no-flag"
        made.append((0x2000, sub2, 0, 0))
        if sound > 0 or mutation == "sound-always":
            sounds.append(sound)
    return made, sounds, flag


class Rig:
    def __init__(self):
        self.e = m = emu.Emu()
        data = m.alloc(0x1000)
        self.rows = m.alloc(0x1A4 * 2)
        m.w32(data + 0xB64, self.rows)
        m.w32(data + 0xB6C, 2)
        m.w32(0x744304, data)
        self.missile = m.alloc(0x100)
        self.unit = m.alloc(0x100)
        self.made, self.sounds = [], []
        self.case = None
        m.hook(0x64A3B0, lambda _: self.case[0], 1)
        m.hook(0x45ADF0, lambda _: self.case[1], 0)
        m.hook(0x45AE20, lambda _: self.case[2], 0)
        m.hook(0x4639D0, lambda _: self.unit if self.case[11] else 0, 0)
        m.hook(0x64A280, lambda _: 7, 1)
        m.hook(0x64A210, lambda _: 3, 1)
        m.hook(0x4CD540, self._make, 0)
        m.hook(0x4B9A00, self._sound, 3)
        m.hook(0x4D30C0, lambda _: 0, 0)
        m.hook(0x4CD390, lambda _: 0, 0)

    def _make(self, cur):
        rec = cur.mu.reg_read(emu.UC_X86_REG_ECX)
        m = self.e
        flags, row = m.r32(rec), m.s32(rec + 0x10)
        x, y = (m.s32(rec + 0x14), m.s32(rec + 0x18)) if flags == 0x2001 else (0, 0)
        self.made.append((flags, row, x, y))
        return 1

    def _sound(self, cur):
        self.sounds.append(emu_signed(cur.mu.reg_read(emu.UC_X86_REG_ECX)))
        return 0

    def run(self, case):
        age, x, y, sub1, sub2, sound, p1, p2, p3, p4, seed, has_unit = case
        m = self.e
        self.case, self.made, self.sounds = case, [], []
        row = self.rows + 0x1A4
        m.mu.mem_write(row, bytes(0x1A4))
        for off, value, size in ((0x1E, sub1, 2), (0x20, sub2, 2), (0x34, sound, 2)):
            m.mu.mem_write(row + off, (value & 0xFFFF).to_bytes(size, "little"))
        for k, value in enumerate((p1, p2, p3, p4)):
            m.w32(row + 0x58 + 4 * k, value & MASK)
        m.w32(self.missile + 4, 1)
        m.w32(self.missile + 0x20, seed[0])
        m.w32(self.missile + 0x24, seed[1])
        m.w32(self.unit + 0xC8, 0)
        m.call(ENTRY, ecx=self.missile)
        return self.made, self.sounds, bool(m.r32(self.unit + 0xC8) & 0x40000)


def emu_signed(word):
    word &= MASK
    return word - 0x100000000 if word & 0x80000000 else word


def cases(count, seed):
    rng = random.Random(seed)
    for _ in range(count):
        p1, p2 = rng.choice((10, 20, 0, 5)), rng.choice((23, 45, 0, 10))
        yield (rng.choice((p1, p2, p1 + 1, 0, rng.randrange(60))), rng.randint(0, 3000), rng.randint(0, 3000),
               rng.choice((0x1F0, -1)), rng.choice((0x1F2, -1)), rng.choice((0, 77, -3)), p1, p2,
               rng.choice((3, 0, 1, 5)), rng.choice((1, 0, 2, 4)), (rng.getrandbits(32), rng.getrandbits(32)), rng.random() < 0.85)


def check(rig, mutation=None):
    return [(case, got) for case in cases(2000, 1) if (got := rig.run(case)) != model(case, mutation)]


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
    print("ok: 2000 FUN_004d5dd0 cases, no difference")
    if args.mutation_check:
        for name in MUTATIONS:
            if not check(rig, name):
                sys.exit(f"mutation {name} was not caught")
            print(f"mutation {name}: failed as required")
    return 0


if __name__ == "__main__":
    sys.exit(main())
