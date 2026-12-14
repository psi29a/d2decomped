# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004670a0 (cursor_perspective_adjust) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python cursor_perspective_adjust.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004670a0

FUN_004670a0 (`0x4670a0..0x467120`, EBX a pointer to one coordinate word, one
stack pointer argument, `RET 0x4`) is the cursor coordinate adjust
drlg.md calls "the mouse plus the view's origin". The perspective flag from
`FUN_004f51d0` picks between two paths:

* Off: the first helper (0x45afc0, DAT_007a520c − DAT_007a5214) adds to the
  stack pointer's word and the second (0x45afd0, DAT_007a5208 − 8) to EBX's.
* On: EBX's word first loses `trunc(w/40)`; then the stack word becomes
  `(40 − trunc(new_w/4)) * (y − c) / c + y` with signed division and c the
  truncated half of DAT_0071146c (the height global read at entry); after that
  both helpers add as in the off path.

Both helper calls are plain RETs with no arguments, so their hooks pop none;
neither branch checks a cookie.

## The oracle

The model recomputes every step from the disassembly, wrapping each stored word
to 32 bits like the CPU, and the case values keep signed division far from its
faults (the divisor c never zero). Fixed cases cover the off path, an on path
with a negative coordinate, an on path with a negative odd height so truncating
and flooring the half differ, and an on path where the /40 step changes the /4
bucket. Random cases re-roll everything within safe ranges.

`--mutation-check` flips one formula per defect: `perspective_ignored`,
`scale_floor_div`, `quarter_from_old_word` and `helpers_swapped` all diverge in
fixed case 0; `half_height_floor` in the two fixed cases with a negative odd
height, the last of them on a y whose quotient moves.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4670A0
PERSPECTIVE_ON = 0x4F51D0    # the renderer's perspective flag; plain RET, no args
HELPER_FIRST = 0x45AFC0      # added to the stack pointer's word; plain RET
HELPER_SECOND = 0x45AFD0     # added to EBX's word; plain RET
HEIGHT_GLOBAL = 0x71146C     # the value halved into the divisor c
SCALE_MOD = 40               # the magic-number division step on EBX's word
QUARTER_MOD = 4              # the sign-corrected /4 inside the scaling
CALL_LIMIT = 2000


def _u32(v):
    return v & 0xFFFFFFFF


def trunc_div(a, b):
    """x86 IDIV semantics: toward zero."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


class Rig:
    """Runs FUN_004670a0 on game.exe with the four helpers scripted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.perspective = 1
        self.first_answer = 0
        self.second_answer = 0
        self.calls = []                  # one record per case

    def install(self):
        m = self.machine

        def persp(e):
            self.calls.append("persp")
            return self.perspective & 0xFFFFFFFF

        def first(e):
            self.calls.append("first")
            return _u32(self.first_answer)

        def second(e):
            self.calls.append("second")
            return _u32(self.second_answer)

        m.hook(PERSPECTIVE_ON, persp, 0)
        m.hook(HELPER_FIRST, first, 0)
        m.hook(HELPER_SECOND, second, 0)

    def run_case(self, case):
        """Write the inputs, call the function and hand back both words."""
        m = self.machine
        self.calls.clear()
        self.perspective = case["perspective"]
        self.first_answer = case["first"]
        self.second_answer = case["second"]
        m.w32(HEIGHT_GLOBAL, case["height"])
        word_a = _u32(m.alloc(8))                 # EBX's coordinate word
        word_p = _u32(m.alloc(8))                 # the stack pointer's target
        m.mu.mem_write(word_a, b"\x00" * 8)
        m.mu.mem_write(word_p, b"\x00" * 8)
        m.w32(word_a, case["x"])
        m.w32(word_p, case["y"])
        m.call(FUNC, word_p, regs={"ebx": word_a}, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return _u32(m.r32(word_a)), _u32(m.r32(word_p)), list(self.calls)


def model(case, mutation=None):
    """The final (a_word, p_word) pair and the call order, per the disassembly."""
    x, y = case["x"], case["y"]
    height = case["height"]
    persp_on = case["perspective"] != 0 and mutation != "perspective_ignored"
    order = ["persp", "first", "second"]

    if not persp_on:
        a_final = _u32(x + case["second"])
        p_final = _u32(y + case["first"])
        return a_final, p_final, order

    def q(word, mod):
        if mutation == "scale_floor_div":
            return word // mod                      # floor instead of truncation
        return trunc_div(word, mod)

    # the scaled word stays signed here; only final outputs wrap to 32 bits
    scaled_x = x - q(x, SCALE_MOD)
    if mutation == "quarter_from_old_word":
        quarter = trunc_div(x, QUARTER_MOD)         # the /4 of the old word
    else:
        quarter = trunc_div(scaled_x, QUARTER_MOD)
    if mutation == "half_height_floor":
        half = height // 2                          # floor instead of truncation
    else:
        half = trunc_div(height, 2)
    numerator = (SCALE_MOD - quarter) * (y - half)
    p_scaled = _u32(trunc_div(numerator, half) + y)
    if mutation == "helpers_swapped":
        a_final = _u32(scaled_x + case["first"])
        p_final = _u32(p_scaled + case["second"])
    else:
        a_final = _u32(scaled_x + case["second"])
        p_final = _u32(p_scaled + case["first"])
    return a_final, p_final, order


MUTATIONS = [
    "perspective_ignored",      # fixed case 0 catches it
    "scale_floor_div",
    "half_height_floor",        # a random case with negative odd height
    "quarter_from_old_word",
    "helpers_swapped",
]


def case_from(fixed, rng):
    if fixed is not None:
        return dict(zip(("perspective", "x", "y", "height", "first", "second"), fixed,
                        strict=True))
    x = rng.choice((rng.randrange(-500, 500), rng.randrange(2000)))
    y = rng.randrange(-2000, 2000)
    height = rng.choice((480, -481, 359, -2))
    return {"perspective": rng.choice((0, 1)), "x": x, "y": y, "height": height,
            "first": rng.randrange(-5000, 5000), "second": rng.randrange(-5000, 5000)}


FIXED_CASES = [
    (1, -137, 768, 480, 11, 22),       # on, negative x: truncation vs floor differs at once
    (0, -137, 768, 480, 11, 22),       # the off path with the same inputs
    (1, 95, 100, -481, 11, 22),        # on, negative odd height
    (1, 95, -99, -481, 11, 22),        # on, its y moves the quotient when the half floors
    (1, -81, 300, 480, 7, 8),          # on, and the /40 step moves x across a /4 bucket
]


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, len(FIXED_CASES))
    for number in range(total):
        case = case_from(FIXED_CASES[number] if number < len(FIXED_CASES) else None, rng)
        want_a, want_p, want_order = model(case, mutation)
        a_word, p_word, calls = rig.run_case(case)
        problems = []
        if calls != want_order:
            problems.append(f"helper calls {calls} != expected {want_order}")
        if a_word != want_a:
            problems.append(f"a word {a_word:#x} != expected {want_a:#x}")
        if p_word != want_p:
            problems.append(f"p word {p_word:#x} != expected {want_p:#x}")
        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()