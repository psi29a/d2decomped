# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a6690 (control_panel_skills_hit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python control_panel_skills_hit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004a6690

FUN_004a6690 takes no argument and answers EAX (74 bytes, 0x4a6690..0x4a66da).
char-panel.md lists it as the hit of the skills-side level socket when the
buttons sit on the control panel (`FUN_004f5160` = 2), at W/2+163, bottom
H−8. Measured body:

1. `FUN_00468730` and `FUN_00468740` give the cursor x and y (one instruction
   each, `DAT_0x7a6ab0` and `DAT_0x7a6aac`, cursor-in-offset-rect.md:35);
   the case plants those globals directly.
2. EAX = floor(W/2) over the signed screen width `DAT_0071146c` (CDQ, SUB,
   SAR); LEA EDX,[EAX+0xa3] and ADD EAX,+0xc5 then need x strictly above
   W/2+163 and strictly below W/2+197 (a 34-wide box), y strictly above H−42
   and strictly below H−8 of `DAT_00711470`. Any bound failing answers 0.

Callers `FUN_004a66e0` and `FUN_004a6840` (press and release over it), the
control-panel draws `FUN_004a6a70` and `FUN_004a6b30`. The sibling hit
FUN_004a65e0 uses W/2−194 with the same y band.

## The oracle

Each case plants the width, height and cursor globals and calls; the
observations are EAX, EIP and ESP against a model written from the
disassembly. Negative widths matter: the model reproduces the CDQ/SUB/SAR half,
whose odd negatives round toward zero and which an unsigned shift gets
wrong. The 74-byte body is compared byte for byte before any case runs.
Mutants `lower_bound_inclusive`, `upper_bound_inclusive`,
`round_toward_zero`, `width_33`, `y_band_shifted` and `answer_inverted`
plant model faults; each is caught at the default count and at
`--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4A6690
NAME = "control_panel_skills_hit"
CURSOR_X = 0x7A6AB0          # DAT_0x7a6ab0, read by FUN_00468730
CURSOR_Y = 0x7A6AAC          # DAT_0x7a6aac, read by FUN_00468740
WIDTH = 0x71146C             # the screen width, halved for the box's centre
HEIGHT = 0x711470            # the screen height, from which the y band hangs
LEFT = 163                   # x strictly above W/2 + LEFT ...
RIGHT = 197                  # ... and strictly below W/2 + RIGHT (34 wide)
TOP = -42                    # y strictly above H + TOP ...
BOTTOM = -8                  # ... and strictly below H + BOTTOM
LIMIT = 100                  # no loop, two one-instruction getters
STOCK = ("56" "e89a20fcff" "8bf0" "e8a320fcff" "8bc8" "a16c147100" "99"
         "2bc2" "d1f8" "8d90a3000000" "3bf2" "7e23" "05c5000000" "3bf0"
         "7d1a" "a170147100" "8d50d6" "3bca" "7e0e" "83c0f8" "3bc8" "7d07"
         "b801000000" "5e" "c3" "33c0" "5e" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case plants the four globals and calls."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        stock_bytes(self.machine)

    def run(self, case):
        (seed, width, height, cursor_x, cursor_y) = case
        machine = self.machine
        machine.w32(WIDTH, width & 0xFFFFFFFF)
        machine.w32(HEIGHT, height & 0xFFFFFFFF)
        machine.w32(CURSOR_X, cursor_x & 0xFFFFFFFF)
        machine.w32(CURSOR_Y, cursor_y & 0xFFFFFFFF)
        result = machine.call(ADDR, limit=LIMIT)
        return {"eax": result,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP)}


def half(width):
    """CDQ, SUB EAX,EDX, SAR 1: a negative width gains its sign word before
    the shift, so odd negatives round toward zero and evens are exact."""
    signed = width - (0x100000000 if width >= 0x80000000 else 0)
    return (signed + (1 if signed < 0 else 0)) >> 1


def model(rig, case, mutation=None):
    """What FUN_004a6690 should answer, from the disassembly and the case."""
    (seed, width, height, cursor_x, cursor_y) = case
    signed_x = cursor_x - (0x100000000 if cursor_x >= 0x80000000 else 0)
    signed_y = cursor_y - (0x100000000 if cursor_y >= 0x80000000 else 0)
    # round_toward_zero claims a plain unsigned shift of the width word.
    centre = (width >> 1) if mutation == "round_toward_zero" else half(width)
    left, right = centre + LEFT, centre + RIGHT
    top, bottom = height + TOP, height + BOTTOM
    if mutation == "width_33":
        right -= 1
    if mutation == "y_band_shifted":
        top -= 8
    low_pass = signed_x >= left if mutation == "lower_bound_inclusive" \
        else signed_x > left
    high_pass = signed_x <= right if mutation == "upper_bound_inclusive" \
        else signed_x < right
    y_pass = top < signed_y < bottom
    answer = int(low_pass and high_pass and y_pass)
    if mutation == "answer_inverted":
        answer ^= 1
    return {"eax": answer,
            "eip": emu.RET_MAGIC,
            # PUSH ESI and the plain RET balance; ESP ends at the call base.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000}


def fixed_cases():
    """(seed, width, height, cursor_x, cursor_y): each bound and a negative width."""
    centre = 400
    # At W/2 the box is x in (563, 597); at H it is y in (558, 592).
    return [(seed, 800, 600, x, y)
            for seed, (x, y) in enumerate((
                (562, 570), (563, 570), (564, 570),      # left bound: exclusive
                (596, 570), (597, 570), (598, 570),      # right bound: exclusive
                (580, 557), (580, 558), (580, 559),      # top bound: exclusive
                (580, 591), (580, 592), (580, 593),      # bottom bound: exclusive
            ))] + [
            (20, -800, 600, -220, 570),                   # negative width: inside
            (21, -800, 600, -577, 570),                   # negative width: far outside
            (22, 1, 30, 0, 10),                           # a tiny screen
            (23, 800, 600, centre + 180, 576),            # the middle of the box
            # An odd negative width: half() rounds it up to -35 while the plain
            # shift keeps -36, and x = 161 sits inside the -35 box only.
            (24, -71, 600, 161, 570)]


def random_case(rng):
    width = rng.choice((800, 640, rng.getrandbits(11) * 3 + 1, -(rng.getrandbits(10))))
    height = rng.choice((600, 480, rng.getrandbits(10)))
    centre = half(width & 0xFFFFFFFF)
    cursor_x = centre + rng.choice((157, 162, 163, 164, 180, 196, 197, 202, 0,
                                    rng.getrandbits(12)))
    cursor_y = height + rng.choice((-45, -43, -42, -25, -9, -8, -7, 0,
                                    rng.getrandbits(10) - 512))
    return (rng.getrandbits(16), width & 0xFFFFFFFF, height & 0xFFFFFFFF,
            cursor_x & 0xFFFFFFFF, cursor_y & 0xFFFFFFFF)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("lower_bound_inclusive", "upper_bound_inclusive", "round_toward_zero",
             "width_33", "y_band_shifted", "answer_inverted")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()