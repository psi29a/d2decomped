# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005d5bf0 (the scatter of hit 40 and Shock Web) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python scatter_targets.py --exe /path/to/game.exe --mutation-check
    cd tools/emu && .venv/bin/python scatter_targets.py --inc ../../tests/scatter_targets_cases.inc

# gaps-runs: 005d5bf0

FUN_005d5bf0 (ECX game, EDX a unit; stack owner, row, count, radius, skill,
level; ret 0x18) runs for real: FUN_0056d2c0 asks FUN_00553540 for the unit's
target unit (hooked: none) and reads its path's target point (path +0x10 /
+0x12, FUN_00648a00 / FUN_00648a10); FUN_00650e40 sets the unit's seed (+0x20)
to {target x, 666}; FUN_0045c3e0 draws on it; the start is the path's own spot
(+0x2 / +0x6, FUN_006488c0 / FUN_00648900, the unit a missile, type 3); and
FUN_006492a0's squared distance gates each one. FUN_0059fa30 is hooked and
logs the params block's flags and target words ([0] / [7] / [8]) and the
count of the stack argument order ([1] owner, [4] row, [0xb] skill, [0xc]
level).

The model (rules::scatter_targets): a count of 1 or less or a radius under 2
sends one at the target; else `count` draws of x then y, rand(2r) + target - r,
each sent when its squared distance from the start is 4 or more. The planted
bugs: rand(2r + 1), no reseed, a threshold of 2 or of 5 (3 is the same as 4:
no two squares sum to 3), the single path at a count of 0 only, x and y drawn
in the other order, and the single path's radius test at 1. d2d's Shock Web
(Fight::fire, kShockField) draws rand(2r + 1) on the caster's seed as it is:
the first two of those.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5D5BF0
TARGET_UNIT = 0x553540          # stdcall (game, unit) -> the unit's target unit
MISSILE_MAKE = 0x59FA30         # (ECX game, EDX params) -> one missile
CALL_LIMIT = 200000
MULT = 0x6AC690C5


class CaseFailure(Exception):
    pass


def _s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


class Rng:
    """FUN_0045c3e0 on a {low, high} seed."""

    def __init__(self, low):
        self.low, self.high = low & 0xFFFFFFFF, 666

    def __call__(self, bound):
        if bound < 1:
            return 0
        product = self.low * MULT + self.high
        self.low, self.high = product & 0xFFFFFFFF, (product >> 32) & 0xFFFFFFFF
        return self.low & (bound - 1) if bound & (bound - 1) == 0 else self.low % bound


def model(case, claim=None):
    """The spots sent, from the disassembly; a claim plants one wrong rule."""
    start_x, start_y, target_x, target_y, count, radius = case
    seed = Rng(start_x if claim == "no_reseed" else target_x)
    single = count == 0 if claim == "single_count_zero" else count <= 1
    if single or radius < (1 if claim == "single_radius_one" else 2):
        return [(target_x, target_y)]
    sent = []
    threshold = {"threshold_two": 2, "threshold_five": 5}.get(claim, 4)
    for _ in range(count):
        bound = 2 * radius + 1 if claim == "wide_draw" else 2 * radius
        first = seed(bound)
        second = seed(bound)
        if claim == "y_first":
            first, second = second, first
        spot_x, spot_y = first + target_x - radius, second + target_y - radius
        if (spot_x - start_x) ** 2 + (spot_y - start_y) ** 2 >= threshold:
            sent.append((spot_x, spot_y))
    return sent


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.sent = []
        m = machine
        self.game = m.alloc(0x100)
        self.unit = m.alloc(0x100)
        self.path = m.alloc(0x100)
        m.w32(self.unit, 3)                 # a missile: its spot from its path
        m.w32(self.unit + 0x2C, self.path)

        def make(e):
            params = e.mu.reg_read(UC_X86_REG_EDX)
            self.sent.append((e.r32(params), _s32(e.r32(params + 0x1C)), _s32(e.r32(params + 0x20)),
                              e.r32(params + 4), e.r32(params + 0x10), e.r32(params + 0x2C), e.r32(params + 0x30)))
            return 0

        m.hook(TARGET_UNIT, lambda e: 0, 2)          # stdcall (game, unit), ret 8
        m.hook(MISSILE_MAKE, make, 0)

    def run(self, case):
        start_x, start_y, target_x, target_y, count, radius = case
        m = self.machine
        m.mu.mem_write(self.path + 2, start_x.to_bytes(2, "little"))
        m.mu.mem_write(self.path + 6, start_y.to_bytes(2, "little"))
        m.mu.mem_write(self.path + 0x10, target_x.to_bytes(2, "little"))
        m.mu.mem_write(self.path + 0x12, target_y.to_bytes(2, "little"))
        m.w32(self.unit + 0x20, 0x12345678)
        m.w32(self.unit + 0x24, 0x9ABC)
        del self.sent[:]
        m.call(FUNC, 0x77, 413, count & 0xFFFFFFFF, radius & 0xFFFFFFFF, 288, 3, ecx=self.game, edx=self.unit, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        for flags, _x, _y, owner, row, skill, level in self.sent:
            if (flags, owner, row, skill, level) != (0x420, 0x77, 413, 288, 3):
                raise CaseFailure(f"{case}: params {flags:#x} {owner:#x} {row} {skill} {level}")
        # The seed was set anew: with no draws (the single path) it is {target x, 666} as left;
        # with draws it is that seed stepped twice a draw.
        want = Rng(target_x)
        if not (count <= 1 or radius < 2):
            for _ in range(2 * count):
                want(2)
        if (m.r32(self.unit + 0x20), m.r32(self.unit + 0x24)) != (want.low, want.high):
            raise CaseFailure(f"{case}: seed {m.r32(self.unit + 0x20):#x} {m.r32(self.unit + 0x24):#x}")
        return [(x, y) for _flags, x, y, *_rest in self.sent]


def cases(count, seed):
    rng = random.Random(seed)
    fixed = [(100, 100, 101, 101, 20, 5), (100, 100, 101, 101, 1, 5), (100, 100, 101, 101, 0, 5),
             (100, 100, 101, 101, 20, 1), (100, 100, 101, 101, 20, 2), (100, 100, 101, 101, 2, 2),
             (300, 200, 301, 201, 25, 6), (50, 60, 51, 61, 40, 10), (100, 100, 100, 100, 8, 3)]
    out = list(fixed)
    while len(out) < count:
        start_x, start_y = rng.randrange(20, 3000), rng.randrange(20, 3000)
        out.append((start_x, start_y, start_x + rng.choice((1, 0, -3, 7)), start_y + rng.choice((1, 0, 4, -2)),
                    rng.randrange(0, 45), rng.randrange(0, 12)))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--inc", type=Path, help="write game.exe's spots as C++ rows (tests/scatter_targets_cases.inc)")
    args = parser.parse_args()

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    runs = []
    for case in cases(args.count, args.seed):
        got = rig.run(case)
        want = model(case)
        if got != want:
            raise SystemExit(f"case {case}: game {got} != model {want}")
        runs.append((case, got))
    print(f"ok: {len(runs)} cases for FUN_{FUNC:08x} against stock game.exe")

    if args.mutation_check:
        for claim in ("wide_draw", "no_reseed", "threshold_two", "threshold_five", "single_count_zero", "y_first",
                      "single_radius_one"):
            if all(model(case, claim) == got for case, got in runs):
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught {claim}")
        print("mutants ok")

    if args.inc:
        lines = ["// SPDX-License-Identifier: GPL-3.0-or-later",
                 "// Generated by tools/emu/scatter_targets.py --inc: FUN_005d5bf0's FUN_0059fa30 targets in",
                 "// game.exe 1.14d, {case, start x, start y, target x, target y, count, radius, x, y};",
                 "// a case that sends none has one row with x and y -1. Do not edit.",
                 ""]
        for index, (case, got) in enumerate(runs):
            for x, y in got or [(-1, -1)]:
                lines.append("{ " + ", ".join(str(v) for v in (index, *case, x, y)) + " },")
        args.inc.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {args.inc}")


if __name__ == "__main__":
    main()
