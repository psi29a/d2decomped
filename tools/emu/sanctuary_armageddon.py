# SPDX-License-Identifier: GPL-3.0-or-later
"""Sanctuary's gleams (cltactivefunc 86, FUN_004c97c0) and Armageddon's falling rock (client prg 92, FUN_004f1d80),
run by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python sanctuary_armageddon.py --mutation-check
    uv run python sanctuary_armageddon.py inc > ../../tests/sanctuary_armageddon_cases.inc

Both run on the loaded Skills.txt rows with their calcs (FUN_00646ca0), the missile pick (FUN_004f21b0), the
seed draws (FUN_0045c390, FUN_0045c3e0) and the motion setters (FUN_004da1d0, FUN_004da200) for real. Hooked: the
unit's room and its town test (FUN_00620bb0, FUN_0061ab00), its position (FUN_0045adf0, FUN_0045ae20), the client
missile maker (FUN_004cd540, which keeps the request), the gleam's facing (FUN_006488a0), the target point
(FUN_004c52e0) and the missile's motion record (FUN_0046f060, a planted one each).

A gleam line is `level seed low high count {{x, y, dir}...}`: the caster's client seed (high 666), the seed left,
and each gleam's subtiles off the caster with its facing. A rock line is `skill level {x y z vx vy vz}`: the
motion both pieces get, in the units the setters shift by 11. tests/game/test_sanctuary_armageddon.cpp replays them.

Not covered: the missiles' flight, a unit in town (the hook answers no), a target the maker refuses.
"""
# gaps-runs: 0045c390, 0045c3e0, 004c97c0, 004da1d0, 004da200, 004f1d80, 004f21b0, 00646ca0
import random
import struct
import sys

import drlg
import emu

GLEAMS, ROCK, SANCTUARY, ROCKS = 0x4C97C0, 0x4F1D80, 119, (249, 349)   # Armageddon, Diablogeddon
LEVELS = (1, 2, 5, 12, 20, 27, 40, 60)
AT, POINT = (1000, 2000), (1010, 1990)
MUTANTS = ("circle_closed", "no_two_subtiles", "one_try_fewer")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"sanctuary_armageddon: {what}")


def signed(value):
    """A dword as signed."""
    return value - (value >> 31 << 32)


class Game:
    """game.exe with its tables loaded, a caster and the callees hooked."""

    def __init__(self):
        """Plant the hooks."""
        e = self.e = drlg.boot()
        need(e.r32(e.r32(0x744304) + 0xBA0) > max(ROCKS), "tables not loaded")
        self.caster, self.path = e.alloc(0x400), e.alloc(0x400)
        self.motions = {e.alloc(0x400): e.alloc(0x400) for _ in range(2)}     # each rock piece's missile: its motion record
        self.made = []

        def make(e):
            """FUN_004cd540(ECX request): keep it and the missile's facing."""
            self.made.append({"request": struct.unpack("<23I", e.read(e.mu.reg_read(emu.UC_X86_REG_ECX), 0x5C)), "dir": None})
            missile = list(self.motions)[(len(self.made) - 1) % 2]
            e.w32(missile + 0x2C, self.path)
            return missile

        def face(e):
            """FUN_006488a0(path, facing)."""
            need(e.arg(0) == self.path, "facing path")
            self.made[-1]["dir"] = e.arg(1)
            return 0

        def point(e):
            """FUN_004c52e0(ECX unit, EDX &x, &y): the target point."""
            e.w32(e.mu.reg_read(emu.UC_X86_REG_EDX), POINT[0])
            e.w32(e.arg(0), POINT[1])
            return 1

        e.hook(0x620BB0, lambda e: 0x1111, 1)
        e.hook(0x61AB00, lambda e: 0, 1)
        e.hook(0x45ADF0, lambda e: AT[0], 0)
        e.hook(0x45AE20, lambda e: AT[1], 0)
        e.hook(0x4CD540, make, 0)
        e.hook(0x6488A0, face, 2)
        e.hook(0x4C52E0, point, 1)
        e.hook(0x46F060, lambda e: self.motions[e.mu.reg_read(emu.UC_X86_REG_ECX)], 0)

    def reset(self, seed):
        """A fresh caster with its seed."""
        self.e.mu.mem_write(self.caster, bytes(0x400))
        for motion in self.motions.values():
            self.e.mu.mem_write(motion, bytes(0x400))
        self.e.w32(self.caster + 0x20, seed)
        self.e.w32(self.caster + 0x24, 666)
        self.made = []

    def gleams(self, level, seed):
        """One client frame: (seed left, [(x, y, dir)])."""
        self.reset(seed)
        need(self.e.call(GLEAMS, level, ecx=self.caster, edx=SANCTUARY, limit=20_000_000) == 1, "cltactive 86 refused")
        out = []
        for made in self.made:
            request = made["request"]
            need(request[0] == 0x2001 and request[1] == self.caster and request[11] == SANCTUARY and request[12] == level,
                 f"gleam request {request[:13]}")
            out.append((signed(request[5]) - AT[0], signed(request[6]) - AT[1], made["dir"]))
        return (self.e.r32(self.caster + 0x20), self.e.r32(self.caster + 0x24)), out

    def rock(self, skill, level):
        """One rock: the motion its two pieces end with, each read from its own record."""
        self.reset(1)
        need(self.e.call(ROCK, level, ecx=self.caster, edx=skill, limit=20_000_000) == 1, "prg 92 refused")
        need(len(self.made) == 2, f"{len(self.made)} pieces")
        for made in self.made:
            request = made["request"]
            need(request[0] == 1 and request[1] == self.caster and request[5:7] == POINT and request[11] == skill,
                 f"rock request {request[:13]}")
        words, second = (struct.unpack("<6i", self.e.read(motion + 4, 24)) for motion in self.motions.values())
        need(words == second, f"the pieces' motions differ: {words} {second}")
        need(all(word & 0x7FF == 0 for word in words), "motion not shifted by 11")
        return tuple(word >> 11 for word in words)


def cases(game):
    """Gleam lines at each level on random seeds, then the rock lines."""
    rand = random.Random(86)
    gleams = [(level, seed, *game.gleams(level, seed)) for level in LEVELS for seed in (rand.randrange(1, 2**32) for _ in range(8))]
    # And seeds that put a try exactly on the circle, so that edge is run too.
    first = radius_of(game, 1)
    for level in LEVELS[:4]:
        radius = radius_of(game, level)
        edge = next(seed for seed in range(1, 100_000)
                    if model_gleams(level, seed, radius, first) != model_gleams(level, seed, radius, first, "circle_closed"))
        gleams.append((level, edge, *game.gleams(level, edge)))
    rocks = [(skill, level, game.rock(skill, level)) for skill in ROCKS for level in LEVELS]
    return gleams, rocks


def model_gleams(level, seed, radius, first, mutant=None):
    """The reading of FUN_004c97c0."""
    low, high = seed, 666

    def rand(bound):
        """One step of the seed, its low word in the bound."""
        nonlocal low, high
        product = low * 0x6AC690C5 + high
        low, high = product & 0xFFFFFFFF, product >> 32
        return low % bound

    tries = radius * radius // (first * first) // (rand(18) + 1)
    if mutant == "one_try_fewer":
        tries = max(tries - 1, 0)
    out = []
    for _ in range(tries):
        x, y = rand(2 * radius + 1) - radius, rand(2 * radius + 1) - radius
        inside = x * x + y * y <= radius * radius if mutant == "circle_closed" else x * x + y * y < radius * radius
        if inside:
            two = 0 if mutant == "no_two_subtiles" else 2
            out.append((x + two, y + two, rand(64)))
    return (low, high), out


def radius_of(game, level):
    """Sanctuary's aurarange at `level` (FUN_00646ca0)."""
    e = game.e
    game.reset(1)
    row = e.r32(e.r32(0x744304) + 0xB98) + SANCTUARY * 0x23C
    return e.call(0x646CA0, game.caster, e.r32(row + 0x64), SANCTUARY, level, limit=2_000_000)


def main():
    """Check the reading and its mutants, or print the test's cases."""
    game = Game()
    gleams, rocks = cases(game)
    if "inc" in sys.argv[1:]:
        print("// Stock game.exe 1.14d, FUN_004c97c0 (cltactivefunc 86) and FUN_004f1d80 (client prg 92); generated by")
        print("// tools/emu/sanctuary_armageddon.py. Gleams: level, seed, seed left (low, high), count, {x, y, dir} off the")
        print("// caster in subtiles. Rocks: skill, level, position then velocity (x, y, z).")
        print("#if defined(D2D_GLEAM_CASES)")
        for level, seed, after, out in gleams:
            made = ", ".join(f"{{ {x}, {y}, {facing} }}" for x, y, facing in out)
            print(f"    {{ {level}, {seed}u, {after[0]}u, {after[1]}u, {len(out)}, {{ {{ {made} }} }} }},")
        print("#else")
        for skill, level, words in rocks:
            print(f"    {{ {skill}, {level}, {{ {', '.join(map(str, words))} }} }},")
        print("#endif")
        return
    radii = {level: radius_of(game, level) for level in LEVELS}

    def differ(mutant):
        """How many lines the reading gets wrong."""
        return sum((after, out) != model_gleams(level, seed, radii[level], radii[1], mutant) for level, seed, after, out in gleams)

    need(differ(None) == 0, f"{differ(None)} gleam lines differ from the reading")
    for skill, level, (x, y, z, vx, vy, vz) in rocks:
        need(y == vy == 0 and x > 0 and z > 0 and vx < 0 and vz < 0 and x * -vz == z * -vx, f"rock {skill} {level}")
    print(f"ok: {len(gleams)} Sanctuary frames ({sum(len(out) for *_, out in gleams)} gleams), {len(rocks)} rocks")
    if "--mutation-check" in sys.argv[1:]:
        for mutant in MUTANTS:
            caught = differ(mutant)
            need(caught > 0, f"mutant {mutant} not caught")
            print(f"ok: mutant {mutant} caught ({caught})")


if __name__ == "__main__":
    main()
