# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c8da0 (gdi_trace_line) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python gdi_trace_line.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c8da0

FUN_006c8da0 traces between two points and stores bytes into the draw buffer.
ECX points at a point P {x, y}, EDX points at a point Q {x, y} (four-byte
coordinates), [ebp+8] is the byte to store; `ret 4`, no return value used.

With dx = [P] - [Q] and dy = [P+4] - [Q+4], it walks from Q's coordinates
toward P in 16.16 fixed point over n steps, where n is the smallest positive
integer whose square is at least dx*dx + dy*dy (the loop `do { i++ } while
(i*i < d2)` at 0x6c8de0). If dx and dy are both 0 nothing happens.

Per step it adds q_x = ((dx << 16) as int32) / n to an x accumulator and
rounds the x coordinate whenever |accumulator| >= 0x10000: the delta is
(accumulator + low bits of its sign extension) >> 16 with an arithmetic
shift, and the accumulator keeps what follows. The same happens for y. A
byte lands at [0x7c9154] + y * [0x7c9138] + x while both coordinates are
inside the buffer ([0x7c9138] wide, [0x7c913c] high); positions outside the
bounds are stepped over without a store. The loop ends when its counter
reaches n or a coordinate leaves the bounds.

The oracle writes made-up width/height/base globals, fills the buffer with a
known pattern behind guard regions on both sides, calls the function with two
point structs in fresh memory, and requires the whole allocation to match the
model. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C8DA0
WIDTH = 0x7C9138
HEIGHT = 0x7C913C
BASE = 0x7C9154
GUARD = 128          # guard bytes on each side of the buffer, so a bad store is visible


def u32(value):
    return value & 0xFFFFFFFF


def i32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def tdiv(dividend, divisor):
    """IDIV: division truncating toward zero."""
    a = abs(dividend)
    return -(a // divisor) if dividend < 0 else a // divisor


def round_delta(accumulator):
    """The code's rounding once |accumulator| >= 0x10000.

    CDQ; AND EDX,0xffff keeps the low half of the sign extension (0xFFFF
    when negative); ADD EAX,EDX; SAR EAX,0x16 is an arithmetic shift by 16
    of the wrapped sum.
    """
    low = (accumulator >> 31) & 0xFFFF          # 0 when positive, 0xFFFF when negative
    return i32(u32(accumulator + low)) >> 16


def length(d2):
    """Smallest positive i with i*i >= d2 (the do-while at 0x6c8de0)."""
    i = 0
    while i * i < d2:
        i += 1
    return i


def model(initial, a0x, a0y, a1x, a1y, byte, width, height, mutation):
    """The model for FUN_006c8da0 with an optional planted defect.

    a0 is the ECX point P (the end), a1 the EDX point Q (the start). Returns
    the expected allocation (guard + buffer + guard) after the call; `byte`
    lands at index y * width + x when both coordinates are in bounds.
    """
    out = bytearray(initial)
    if mutation == "start_swapped":                      # bug: walk from P toward Q
        a1x, a1y, a0x, a0y = a0x, a0y, a1x, a1y
    dx = i32(a0x - a1x)
    dy = i32(a0y - a1y)
    if dx == 0 and dy == 0:
        return bytes(out)
    d2 = i32(u32(u32(dx * dx) + u32(dy * dy)))           # IMUL keeps the low word, TEST is signed

    n = length(d2)
    if mutation == "n_floor":                            # bug: floor(sqrt(d2)) instead of ceil
        i = 0
        while (i + 1) * (i + 1) <= d2:
            i += 1
        n = i
    step_x = tdiv(i32(u32(dx << 16)), n)
    step_y = tdiv(i32(u32(dy << 16)), n)

    bound_w, bound_h = (width, height)
    if mutation == "bounds_swapped":                     # bug: x against height, y against width
        bound_w, bound_h = height, width
    if mutation == "y_bound_inclusive":                  # bug: y may reach height
        bound_h = height + 1

    eff_n = n + 1 if mutation == "counter_ge_off_one" else n   # bug: one step too many

    x, y = a1x, a1y
    frac_x = frac_y = 0
    i = 0

    def advance(frac, q):
        """Accumulate one step; return (new fraction, applied delta)."""
        value = u32(frac + q)
        signed = i32(value)
        if mutation == "skip_negative_round":            # bug: never round on the negative side
            need = signed >= 0x10000
        else:
            need = signed >= 0x10000 or signed <= -0x10000
        if not need:
            return value, 0
        delta = round_delta(signed)
        return u32(value - u32(delta << 16)), delta

    def store(x_, y_):
        out[GUARD + y_ * width + x_] = byte & 0xFF

    while True:
        # top of the loop (0x6c8e20): bounds first, then a store and a fall-through to the advance block
        if 0 <= y < bound_h and 0 <= x < bound_w:
            store(x, y)
            i += 1
            if i >= eff_n:
                return bytes(out)
            while True:
                # advance block after a store (0x6c8ed0): move, then bounds, then another store
                frac_x, delta = advance(frac_x, step_x)
                x = i32(x + delta)
                if x < 0 or x >= bound_w:
                    return bytes(out)
                frac_y, delta = advance(frac_y, step_y)
                y = i32(y + delta)
                if y < 0 or y >= bound_h:
                    return bytes(out)
                store(x, y)
                i += 1
                if not (i < eff_n):
                    return bytes(out)
        else:
            # advance-only block for out-of-bounds positions (0x6c8e37), then loop back to the top
            frac_x, delta = advance(frac_x, step_x)
            x = i32(x + delta)
            frac_y, delta = advance(frac_y, step_y)
            y = i32(y + delta)
            if i >= eff_n:
                return bytes(out)
            i += 1


def fixed_cases():
    # Boundary sweeps on both sides: the start is a corner and every end pairs
    # -1 / 0 / max-1 / max against width (x) and height (y), both directions.
    cases = []
    for width, height in ((4, 3), (5, 4)):
        corners = ((0, 0), (width - 1, height - 1))
        edges = [v for v in (-1, 0, width - 1, width)]
        for sx, sy in corners:
            for ex in edges:
                cases.append((width, height, ex, sy, sx, sy, 0x5A))
                cases.append((width, height, sx, sy, ex, sy, 0xA7))
            for ey in (-1, 0, height - 1, height):
                cases.append((width, height, sx, ey, sy, sx, 0x3C))
    # a horizontal and a diagonal run far outside the buffer on both sides
    cases += [
        (8, 8, -60, -60, 60, 60, 0x11),
        (8, 8, 60, 60, -60, -60, 0xEE),
    ]
    return cases


def random_cases(rng, n):
    cases = []
    for _ in range(n):
        width = rng.randint(1, 32)
        height = rng.randint(1, 32)
        lo_x, hi_x = -64, width + 64
        lo_y, hi_y = -64, height + 64
        a0 = (rng.randint(lo_x, hi_x), rng.randint(lo_y, hi_y))
        a1 = (rng.randint(lo_x, hi_x), rng.randint(lo_y, hi_y))
        cases.append((width, height, a0[0], a0[1], a1[0], a1[1], rng.getrandbits(8)))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases() + random_cases(rng, args.count - len(fixed_cases()))

    def pattern(width, height):
        return (b"\xab" * GUARD + bytes(i % 256 for i in range(width * height)) + b"\xab" * GUARD)

    def run_case(width, height, a0x, a0y, a1x, a1y, byte):
        size = width * height
        buf = machine.alloc(GUARD + size + GUARD)
        machine.mu.mem_write(buf, pattern(width, height))
        p0 = machine.alloc(8)
        p1 = machine.alloc(8)
        machine.w32(p0, a0x & 0xFFFFFFFF)                # ECX point P {x, y}
        machine.w32(p0 + 4, a0y & 0xFFFFFFFF)
        machine.w32(p1, a1x & 0xFFFFFFFF)                # EDX point Q {x, y}
        machine.w32(p1 + 4, a1y & 0xFFFFFFFF)
        machine.w32(WIDTH, width)
        machine.w32(HEIGHT, height)
        machine.w32(BASE, buf + GUARD)
        machine.call(ADDR, byte, ecx=p0, edx=p1, limit=1_000_000)
        return machine.read(buf, GUARD + size + GUARD)

    for number, (width, height, a0x, a0y, a1x, a1y, byte) in enumerate(cases):
        got = run_case(width, height, a0x, a0y, a1x, a1y, byte)
        want = model(pattern(width, height), a0x, a0y, a1x, a1y, byte, width, height, None)
        if got != want:
            raise SystemExit(
                f"case {number} W={width} H={height} P=({a0x},{a0y}) Q=({a1x},{a1y}) "
                f"byte={byte:#x} first difference at buffer index "
                f"{next(i for i, (g, w) in enumerate(zip(got, want)) if g != w)}")
    print(f"ok: {len(cases)} cases of FUN_006c8da0 (gdi_trace_line)")

    if args.mutation_check:
        for mutation in (
                "start_swapped", "bounds_swapped", "y_bound_inclusive",
                "n_floor", "counter_ge_off_one", "skip_negative_round"):
            first_bad = None
            for number, (width, height, a0x, a0y, a1x, a1y, byte) in enumerate(cases):
                got = run_case(width, height, a0x, a0y, a1x, a1y, byte)
                want = model(pattern(width, height), a0x, a0y, a1x, a1y,
                             byte, width, height, mutation)
                if got != want:
                    first_bad = (number, width, height, a0x, a0y, a1x, a1y, byte, got, want)
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, width, height, a0x, a0y, a1x, a1y, byte, got, want = first_bad
            index = next(i for i, (g, w) in enumerate(zip(got, want)) if g != w)
            print(
                f"caught {mutation}: case {number} W={width} H={height} "
                f"P=({a0x},{a0y}) Q=({a1x},{a1y}) byte={byte:#x} "
                f"buffer index {index - GUARD} differs (want={want[index - GUARD]:#x}, got={got[index - GUARD]:#x})")


if __name__ == "__main__":
    main()