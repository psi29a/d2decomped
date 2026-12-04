# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f7da0 (view_box_set) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python view_box_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f7da0

FUN_004f7da0 seeds the view box globals from ECX (x), EDX (y) and a mode read
from [0x7c8cc4] (no stack cleanup, plain RET). The mode drives two arithmetic
steps on x: mode 1 replaces x by x - ((x - sgn(x)) >> 1) with an arithmetic
shift; mode 2 leaves x alone but puts that same shifted value in ESI; every
other mode leaves ESI = 0. EDI then holds y - 0x2f, and the store block writes
x (in its adjusted form), the two LEA offsets of it, the EDI family, ESI and
the constants 0, 0xfffffff0 and 0xffffffe0 across DAT_007c9780..007c97a4,
DAT_007ca318/007ca31c and DAT_007d2320..007d233c. The only caller is
FUN_004f8de0 at 0x4f8e2f, which passes its second stack arg in ECX and the first
in EDX.

The harness initializes every global the function touches with a distinct
pattern before each call and compares all of them afterwards, so any slot whose
value drifts shows up even when two arms could coincidentally agree elsewhere.
Draws cover modes 0/1/2 plus others, x on both sides of zero including one
above 0x80000000 (so the signed shift and the CDQ sign disagree visibly) and y
at -0x2f/-0x3f offsets as well as small values.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4F7DA0

MODE_G = 0x7C8CC4                        # the mode selector the function reads
GLOBS = (                                # every global the function writes, u32 each
    "0x7c9780", "0x7c9784", "0x7c9788", "0x7c978c", "0x7c9790", "0x7c9794",
    "0x7c9798", "0x7c979c", "0x7c97a0", "0x7c97a4", "0x7ca318", "0x7ca31c",
    "0x7d2320", "0x7d2324", "0x7d2328", "0x7d232c", "0x7d2330", "0x7d2334",
    "0x7d2338", "0x7d233c",
)


def sgn(value):
    return -1 if value >= 0x80000000 else 0      # CDQ leaves 0 or -1


def half_sar(value, mutation):
    """(value - sgn) >> 1 with an arithmetic shift, or a logical one as the bug."""
    t = (value - sgn(value)) & 0xFFFFFFFF
    if mutation == "sar_is_logical":             # bug: SHR instead of SAR
        return t >> 1
    signed = t - 0x100000000 if t >= 0x80000000 else t
    return signed >> 1


def model(mode, x_in, y_in, mutation):
    """The expected value of each global for FUN_004f7da0."""
    if mode == 1 and mutation != "mode1_skips_centering":   # CMP EAX,0x1 arm
        x_used = (x_in - half_sar(x_in & 0xFFFFFFFF, mutation)) & 0xFFFFFFFF
        esi = 0                                  # the mode-1 arm never touches ESI
    elif mode == 2:
        shift = half_sar(x_in & 0xFFFFFFFF, mutation) & 0xFFFFFFFF   # MOV ESI,EAX; SAR ESI,1
        x_used = shift if mutation == "mode2_centers_ecx_too" else x_in & 0xFFFFFFFF
        esi = 0 if mutation == "mode2_esi_zeroed" else shift         # this arm leaves ECX raw
    else:                                        # any other mode: ESI stays zeroed
        x_used = x_in & 0xFFFFFFFF
        esi = 0

    edi = (y_in - 0x2F) & 0xFFFFFFFF             # LEA EDI,[EDX-0x2f]
    if mutation == "y_offset_off_by_one":        # bug: y - 0x2e instead of y - 0x2f
        edi = (y_in - 0x2E) & 0xFFFFFFFF

    out = {}
    for name in GLOBS:                           # fill with recognisable junk first
        out[name] = None
    box = (esi - 0x20) & 0xFFFFFFFF              # LEA EAX,[ESI-0x20]
    edx1 = (edi - 0x10) & 0xFFFFFFFF             # LEA EDX,[EDI-0x10] = y-0x3f
    eax2 = (edi - 0x20) & 0xFFFFFFFF             # LEA EAX,[EDI-0x20] = y-0x4f
    edx2 = (x_used - 0x20) & 0xFFFFFFFF          # LEA EDX,[ECX-0x20] on the adjusted x

    out["0x7c9788"] = box
    out["0x7c9794"] = box
    out["0x7d2338"] = edi
    out["0x7c979c"] = edx1
    out["0x7c978c"] = edi
    out["0x7c97a0"] = edi
    out["0x7c97a4"] = esi                        # MOV [7c97a4],ESI after the mode arms
    out["0x7d2328"] = esi
    out["0x7ca318"] = esi
    out["0x7d2330"] = 0xFFFFFFF0
    out["0x7c9798"] = x_used                     # MOV [7c9798],ECX
    out["0x7c9780"] = 0
    out["0x7d2320"] = edx2
    out["0x7d232c"] = 0xFFFFFFE0
    out["0x7d2324"] = x_used                     # MOV [7d2324],ECX
    out["0x7ca31c"] = 0
    out["0x7c9790"] = eax2                       # the y-0x4f LEA lands here
    out["0x7c9784"] = edx2                       # MOV [7c9784],EDX still holds x-0x20
    out["0x7d2334"] = 0
    out["0x7d233c"] = x_used                     # MOV [7d233c],ECX
    return out


def draw(rng):
    """One case; modes plus x/y around the interesting offsets."""
    mode = rng.choice((0, 1, 2, 3, rng.randrange(4, 8)))
    x_pool = [-9, -8, -7, -2, -1, 0, 1, 2, 5, 6, -0x20, 0x20]
    y_pool = (0, 1, 0x2E, 0x2F, 0x30, 0xFFFFFFFF)
    x_in = rng.choice(x_pool + [rng.randrange(0x80000000, 0x100000000),
                                rng.randrange(0, 0x80000000)]) if rng.random() < 0.5 \
        else rng.choice(x_pool)
    y_in = rng.choice(y_pool) if rng.random() < 0.7 else rng.randrange(0x100000000)
    return mode, x_in & 0xFFFFFFFF, y_in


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

    rng = random.Random(args.seed)
    machine = emu.Emu(str(exe))
    cases = [draw(rng) for _ in range(args.count)]

    def check_one(mode, x_in, y_in, mutation):
        machine.w32(MODE_G, mode)                 # the selector lives in the image's .data
        # The globals are scattered across two far-apart regions; write each one directly.
        for index, name in enumerate(GLOBS):
            machine.w32(int(name, 16), 0xC0DE0000 | (index << 8) | index)
        got = machine.call(ADDR, edx=y_in, ecx=x_in, limit=10_000) & 0xFFFFFFFF
        want = model(mode, x_in, y_in, mutation)
        problems = []
        for name in GLOBS:
            after = machine.r32(int(name, 16))
            if after != want[name]:
                problems.append(f"{name}={after:#x} want={want[name]:#x}")
        # EAX at the RET still holds the y-0x4f LEA (nothing overwrites it afterwards).
        want_ret = ((y_in - 0x2F) - 0x20) & 0xFFFFFFFF if mutation != "y_offset_off_by_one" \
            else ((y_in - 0x2E) - 0x20) & 0xFFFFFFFF
        if got != want_ret:
            problems.append(f"EAX={got:#x} want={want_ret:#x}")
        return problems

    for number, case in enumerate(cases):
        problems = check_one(*case, None)
        if problems:
            raise SystemExit(f"case {number}: mode={case[0]} x={case[1]:#x} y={case[2]:#x}: "
                             + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_004f7da0 (view_box_set)")

    if args.mutation_check:
        for mutation in ("mode1_skips_centering", "mode2_centers_ecx_too",
                         "mode2_esi_zeroed", "sar_is_logical", "y_offset_off_by_one"):
            caught = None
            for number, case in enumerate(cases):
                problems = check_one(*case, mutation)
                if problems:
                    caught = (number, case, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, case, problem = caught
            print(f"caught {mutation}: case {number} mode={case[0]} x={case[1]:#x} y={case[2]:#x} {problem}")


if __name__ == "__main__":
    main()