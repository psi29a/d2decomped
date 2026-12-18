# SPDX-License-Identifier: GPL-3.0-or-later
"""A shapeshifted player's attack rate as the oracle: FUN_00646170.

Run: uv run python shifted_speed.py [--mutation-check]
     uv run python shifted_speed.py inc --out ../../tests/shifted_speed_cases.inc

FUN_00646170 (stdcall unit) runs for real. Hooked: FUN_0063a400 (the unit's +0xc8 bit 3, a disguise held:
the case's 0 / 1), FUN_00623990 (the weapon in hand: a fake item or none) and FUN_0062a710 (that weapon's
attack frames: the case's value, any dword). The unit is a type (+0, 0 a player) and +0x48 (the frames of
its mode << 8, any dword). FUN_00623f50's attack branch takes the answer for AnimData's speed when it isn't 0
(under a meleeonly state, FUN_0063a7b0(unit, 0x26)).

The model is rules::shifted_attack_speed re-stated, behind Fight::shifted_rate's gate (a player with a
disguise): 19 with no weapon, 0 for a weapon time below 1, else (+0x48 & ~0xff) / time, the signed dword
truncated. `inc` writes the player-with-disguise cases (frames_256, the weapon time d2d passes, game.exe's
answer) for tests/test_shifted_speed.cpp; the other cases answer 0 and are checked here only.
"""
import argparse
import random
import sys
from pathlib import Path

import emu

FUN = 0x646170
CALL_LIMIT = 10_000
MUT = set()


def s32(value):
    """The dword as a signed int."""
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value >> 31 else value


def gen(count, seed):
    """Cases: (type, disguised, armed, weapon time, +0x48)."""
    rng = random.Random(seed)
    word = lambda: rng.choice((0, 0x100, 0x7FF, 0x800, 0x1100, 0xFF00, 0x7FFFFFFF, 0x80000000, 0xFFFFFF00,
                               0xFFFFFFFF, rng.randrange(1, 40) << 8, rng.randrange(1, 40) << 8 | rng.randrange(256),
                               rng.getrandbits(32)))
    time = lambda: rng.choice((0, -1, 1, 2, 7, 8, 19, 45, 0x7FFFFFFF, -0x80000000, rng.randrange(1, 64),
                               rng.randrange(-64, 0), s32(rng.getrandbits(32))))
    cases = []
    for _ in range(count):
        cases.append((rng.choice((0, 0, 0, 0, 1, 2, 3)), rng.choice((1, 1, 1, 0)), rng.choice((1, 1, 0)), time(), word()))
    return cases


def model(case):
    """rules::shifted_attack_speed behind Fight::shifted_rate's gate, as a dword."""
    kind, disguised, armed, time, frames = case
    if kind != 0 or not disguised:
        return 0
    if not armed:
        time = 19 if "no-weapon" not in MUT else 20
    if time < 1 or ("zero-time" in MUT and time == 1):
        return 0
    masked = s32(frames & (0xFFFFFF00 if "no-mask" not in MUT else 0xFFFFFFFF))
    quotient = abs(masked) // time
    if "floor" in MUT and masked < 0 and abs(masked) % time:
        quotient += 1
    return (quotient if masked >= 0 else -quotient) & 0xFFFFFFFF


class Game:
    """game.exe with FUN_00646170's callees hooked to the current case."""

    def __init__(self, exe=None):
        self.e = e = emu.Emu(exe)
        self.unit, self.item = e.alloc(0x100), e.alloc(0x40)
        self.case = None
        e.hook(0x63A400, lambda _: self.case[1], 1)
        e.hook(0x623990, lambda _: self.item if self.case[2] else 0, 2)
        e.hook(0x62A710, lambda _: self.case[3] & 0xFFFFFFFF, 2)

    def run(self, case):
        """game.exe's answer for one case, as a dword."""
        e = self.e
        self.case = case
        e.w32(self.unit, case[0])
        e.w32(self.unit + 0x48, case[4])
        got = e.call(FUN, self.unit, limit=CALL_LIMIT)
        if e.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("FUN_00646170 stopped before its return")
        return got & 0xFFFFFFFF


def compare(game, cases):
    """Cases where the model and game.exe differ."""
    return [(case, game.run(case), model(case)) for case in cases if game.run(case) != model(case)]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", choices=("check", "inc"), default="check")
    parser.add_argument("--count", type=int, default=4000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--exe")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    game, cases = Game(args.exe), gen(args.count, args.seed)
    if args.mutation_check:
        missed = []
        for name in ("no-weapon", "zero-time", "no-mask", "floor"):
            MUT.clear()
            MUT.add(name)
            if not compare(game, cases):
                missed.append(name)
        MUT.clear()
        if missed:
            sys.exit(f"mutations not caught: {', '.join(missed)}")
        print("ok: 4 of 4 mutations caught")
        return
    bad = compare(game, cases)
    for case, got, want in bad[:20]:
        print(f"DIFF {case}: game.exe {got:#x}, model {want:#x}")
    if bad:
        sys.exit(f"{len(bad)} of {len(cases)} cases differ")
    if args.mode == "inc":
        rows = []
        for case in cases:
            if case[0] != 0 or not case[1]:
                continue
            frames = s32(case[4])
            time = case[3] if case[2] else 19
            lit = lambda value: "-2147483647 - 1" if value == -(1 << 31) else str(value)   # no unary minus on 2147483648
            rows.append(f"    {{ {lit(frames)}, {lit(time)}, {lit(s32(game.run(case)))} }},")
        text = ("// Stock game.exe 1.14d, FUN_00646170 for a player with a disguise; generated by tools/emu/shifted_speed.py inc.\n"
                "// +0x48 (frames_256), the weapon time d2d passes (19 with no weapon), game.exe's answer.\n"
                "inline constexpr ShiftCase kShiftCases[] = {\n" + "\n".join(rows) + "\n};\n")
        (args.out or Path("shifted_speed_cases.inc")).write_text(text, newline="\n")
        print(f"ok: {len(rows)} cases written")
        return
    print(f"ok: {len(cases)} FUN_00646170 cases match")


if __name__ == "__main__":
    main()
