# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c8c50 (gdi_set_pixel) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python gdi_set_pixel.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c8c50

FUN_006c8c50 stores one byte into the draw buffer with bounds checks: ECX is
x, EDX is y, [ebp+8] is the byte. It stores the byte at [0x7c9154] + y *
[0x7c9138] + x only when 0 <= x < [0x7c9138] and 0 <= y < [0x7c913c];
otherwise it leaves the buffer untouched. `ret 4`, no return value. No caller
in the image (XrefsTo: 0). A byte-identical twin is at 0x512900 (DirectDraw).
[0x7c9138] is the buffer width, [0x7c913c] its height and [0x7c9154] its base
(gdi-driver.md).

The oracle sets the width/height/base globals to made-up values, fills the
buffer with a known pattern (with guard regions on both sides), calls the
function, and requires the whole allocation to match the model.
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C8C50
WIDTH = 0x7C9138
HEIGHT = 0x7C913C
BASE = 0x7C9154
GUARD = 128          # guard bytes on each side of the buffer, so an out-of-bounds store is visible


def model(initial, x, y, byte, width, height, mutation):
    """The model for FUN_006c8c50, with an optional planted defect.

    Returns the expected allocation (guard + buffer + guard) after the call.
    The byte is stored at buffer index y * width + x when 0 <= x < width and
    0 <= y < height; otherwise the allocation is unchanged.
    """
    out = bytearray(initial)
    buf_off = GUARD
    if mutation == "x_bound_inclusive":
        cond = (0 <= x <= width) and (0 <= y < height)      # bug: x <= width
        val, stride = byte & 0xFF, width
    elif mutation == "y_bound_inclusive":
        cond = (0 <= x < width) and (0 <= y <= height)      # bug: y <= height
        val, stride = byte & 0xFF, width
    elif mutation == "x_negative_allowed":
        cond = (-1 <= x < width) and (0 <= y < height)      # bug: allows x == -1
        val, stride = byte & 0xFF, width
    elif mutation == "stride_wrong":
        cond = (0 <= x < width) and (0 <= y < height)       # bug: stride width + 1
        val, stride = byte & 0xFF, width + 1
    elif mutation == "no_store":
        cond = False                                        # bug: never stores
        val, stride = byte & 0xFF, width
    elif mutation == "wrong_byte":
        cond = (0 <= x < width) and (0 <= y < height)       # bug: stores byte + 1
        val, stride = (byte + 1) & 0xFF, width
    else:                                                   # correct
        cond = (0 <= x < width) and (0 <= y < height)
        val, stride = byte & 0xFF, width
    if cond:
        off = buf_off + y * stride + x
        if 0 <= off < len(out):
            out[off] = val
    return bytes(out)


def fixed_cases():
    # (width, height, x, y, byte): x and y cover every boundary (-1, 0, max-1,
    # max) on both sides; byte is non-zero so a store is visible against the
    # initial pattern.
    cases = []
    for width, height in ((3, 2), (4, 3)):
        for x in (-1, 0, width - 1, width):
            for y in (-1, 0, height - 1, height):
                cases.append((width, height, x, y, 0x5A))
    return cases


def random_cases(rng, n):
    cases = []
    for _ in range(n):
        width = rng.randint(1, 64)
        height = rng.randint(1, 64)
        x = rng.randint(-2, width + 1)
        y = rng.randint(-2, height + 1)
        byte = rng.getrandbits(8)
        cases.append((width, height, x, y, byte))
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

    def run_case(width, height, x, y, byte):
        size = width * height
        buf = machine.alloc(GUARD + size + GUARD)
        # initial pattern in the buffer region, 0xAB in the guards
        machine.mu.mem_write(buf, b"\xab" * GUARD + bytes(i % 256 for i in range(size)) + b"\xab" * GUARD)
        machine.w32(WIDTH, width)
        machine.w32(HEIGHT, height)
        machine.w32(BASE, buf + GUARD)
        machine.call(ADDR, byte, ecx=x & 0xFFFFFFFF, edx=y & 0xFFFFFFFF, limit=100_000)
        return machine.read(buf, GUARD + size + GUARD)

    for number, (width, height, x, y, byte) in enumerate(cases):
        got = run_case(width, height, x, y, byte)
        initial = b"\xab" * GUARD + bytes(i % 256 for i in range(width * height)) + b"\xab" * GUARD
        want = model(initial, x, y, byte, width, height, None)
        if got != want:
            raise SystemExit(
                f"case {number} width={width} height={height} x={x} y={y} byte={byte:#x} "
                f"got={got.hex()} want={want.hex()}")
    print(f"ok: {len(cases)} cases of FUN_006c8c50 (gdi_set_pixel)")
    if args.mutation_check:
        for mutation in (
            "x_bound_inclusive", "y_bound_inclusive", "x_negative_allowed",
            "stride_wrong", "no_store", "wrong_byte"):
            first_bad = None
            for number, (width, height, x, y, byte) in enumerate(cases):
                got = run_case(width, height, x, y, byte)
                initial = b"\xab" * GUARD + bytes(i % 256 for i in range(width * height)) + b"\xab" * GUARD
                want = model(initial, x, y, byte, width, height, mutation)
                if got != want:
                    first_bad = (number, width, height, x, y, byte, got, want)
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, width, height, x, y, byte, got, want = first_bad
            print(
                f"caught {mutation}: case {number} width={width} height={height} x={x} "
                f"y={y} byte={byte:#x} got={got.hex()} want={want.hex()}")


if __name__ == "__main__":
    main()
