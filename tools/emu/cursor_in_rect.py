# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0048a790 (cursor position against caller-supplied bounds) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python cursor_in_rect.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0048a790

FUN_0048a790 is a stdcall leaf of RET 0x10 with four dword stack arguments.
It reads the cursor's x and y through FUN_00468730 (DAT_0x7a6ab0) and
FUN_00468740 (DAT_0x7a6aac), then returns 1 only when both are inside, or on
the edges of, the bounds taken from the arguments:

    x >= arg1 and x <= arg3   and   y >= arg2 and y <= arg4

Every compare is signed; one failing test anywhere zeroes EAX before RET.
Only caller FUN_0048ba50 calls it, at 0x48bb14 (once) and 0x48bb65 (inside a
walk over the records at DAT_007bcd38); after a hit there it feeds hand-index
selection.

The harness hooks both getters with per-case values so the two calls are
observed (counts must be one each), passes bounds from drawn tuples that put
x and y on, just outside, and beyond both sides of every bound, including
signed extremes, then compares EAX against the model. Mutants: treat each
edge exclusive, compare unsigned, swap which argument bounds x versus y, and
swap lo/hi per axis; each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x48A790

GET_X = 0x468730               # returns DAT_0x7a6ab0 (cursor x)
GET_Y = 0x468740               # returns DAT_0x7a6aac (cursor y)


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def model(x_bits, y_bits, bounds, mutation):
    x, y = s32(x_bits), s32(y_bits)
    lo_x, lo_y, hi_x, hi_y = (s32(b) for b in bounds)
    if mutation == "swap_xy_bounds":               # bug: x uses the y pair and vice versa
        lo_x, hi_x, lo_y, hi_y = lo_y, hi_y, lo_x, hi_x
    if mutation == "swap_lo_hi_x":                 # bug: per-axis bounds reversed
        lo_x, hi_x = hi_x, lo_x
    exclusive_axis = {"edge_exclusive_x": "x", "edge_exclusive_y": "y"}.get(mutation)
    inside = True
    for i, (v, lo, hi) in enumerate(((x, lo_x, hi_x), (y, lo_y, hi_y))):
        axis = "x" if i == 0 else "y"
        if mutation == f"unsigned_{axis}":                       # bug: unsigned compare on that axis
            ok = (lo & 0xFFFFFFFF) <= (v & 0xFFFFFFFF) <= (hi & 0xFFFFFFFF)
        elif exclusive_axis == axis:                             # bug: that axis keeps its edges
            ok = lo < v < hi
        else:
            ok = lo <= v <= hi
        inside &= ok
    return int(inside)


def run_case(machine, state, x_bits, y_bits, bounds, mutation):
    state["x"], state["y"] = s32(x_bits), s32(y_bits)
    result = machine.call(ADDR, *bounds, limit=2_000)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{ADDR:08x} did not return within the budget")
    problems = []
    if state["counts"] != [1, 1]:
        problems.append(f"getter calls {state['counts']} want [1, 1]")
    want = model(x_bits, y_bits, bounds, mutation)
    got = result & 0xFFFFFFFF
    if got != want:
        problems.append(f"result {got:#x} want {want:#x}")
    return problems


def draw_cases(rng, count):
    pool = (0, -1, 1, -2, 64, 65, 320, 321, 0x7FFFFFFF, -0x80000000)
    cases = []
    for _ in range(count):
        lo_x = rng.randrange(-10, 70)
        hi_x = lo_x + rng.choice((-2, -1, 0, 1, 2, rng.randrange(0, 40)))
        lo_y = rng.randrange(-10, 70)
        hi_y = lo_y + rng.choice((-2, -1, 0, 1, 2, rng.randrange(0, 40)))
        x = rng.choice((lo_x - 1, lo_x, lo_x + 1, hi_x - 1, hi_x, hi_x + 1,
                        (lo_x + hi_x) // 2, rng.choice(pool)))
        y = rng.choice((lo_y - 1, lo_y, lo_y + 1, hi_y - 1, hi_y, hi_y + 1,
                        (lo_y + hi_y) // 2, rng.choice(pool)))
        cases.append((x & 0xFFFFFFFF, y & 0xFFFFFFFF, (lo_x, lo_y, hi_x, hi_y)))
    return cases


MUTATIONS = ("edge_exclusive_x", "edge_exclusive_y", "unsigned_x", "swap_xy_bounds", "swap_lo_hi_x")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rng = random.Random(args.seed)
    machine = emu.Emu(str(exe))
    state = {"x": 0, "y": 0, "counts": [0, 0]}
    machine.hook(GET_X, lambda e: (state["counts"].__setitem__(0, state["counts"][0] + 1), state["x"])[1], 0)
    machine.hook(GET_Y, lambda e: (state["counts"].__setitem__(1, state["counts"][1] + 1), state["y"])[1], 0)

    fixed = [
        (320, 320, (0, 0, 640, 480)),               # centre of the screen: inside
        (0, 0, (0, 0, 640, 480)),                   # exactly on all four edges: inside
        (-1, 240, (0, 0, 640, 480)),                # one below the left edge
        (641, 240, (0, 0, 640, 480)),               # one past the right edge
        (320, -1, (0, 0, 640, 480)),                # one above the top edge
        (-1, -1, (0x7FFFFFFF, -0x80000000, -0x80000000, 0x7FFFFFFF)),  # empty inverted box with extremes
    ]
    cases = fixed + draw_cases(rng, args.count - len(fixed))

    for number, case in enumerate(cases):
        state["counts"] = [0, 0]
        problems = run_case(machine, state, *case, None)
        if problems:
            raise SystemExit(f"case {number}: x={case[0]:#x} y={case[1]:#x} bounds={case[2]}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_0048a790 (cursor_in_rect)")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = None
            for number, case in enumerate(cases):
                state["counts"] = [0, 0]
                problems = run_case(machine, state, *case, mutation)
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: case {caught[0]} {caught[1]}")


if __name__ == "__main__":
    main()