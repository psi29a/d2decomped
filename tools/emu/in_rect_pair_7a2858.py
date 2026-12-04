# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00489430 (in_rect_pair_7a2858) and its near-twin FUN_00489480
(in_rect_pair_7a2858_b) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python in_rect_pair_7a2858.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00489430 00489480

Each function is a fastcall predicate over three globals: EAX must sit strictly
between [0x7a2858] + gap - 0x20 and [0x7a2858] + gap, gap being the body's
constant (0xff for 0x489430, so 0xdf..0xff; 0x133 for 0x489480, so
0x113..0x133), and EDX strictly between [0x7a285c]+[0x711470]-0x60
and that sum minus 0x40; all four compares are signed (JLE/JGE), so the return
is 1 only inside both rectangles, else 0. Both call sites FUN_00489580 and
FUN_00492310 use each function. The two bodies differ in those two constants,
so the oracle runs the same model at both addresses with the gap it carries.

Draws set the three globals ([0x7a2858] from -64 to 63, [0x7a285c] negative,
[0x711470] positive and small, so the y window stays in signed range) and put
EAX and EDX on or next to each edge (edge-1, edge, edge+1 on both sides), so an
off-by-one or a flipped strictness on a side diverges.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
G_A, G_S = 0x7A2858, 0x7A285C           # the two rectangle origins
G_B = 0x711470                          # added to the y origin

FUNCS = ((0x489430, 0xFF), (0x489480, 0x133))     # address, gap constant


def model(g_a, g_s, g_b, eax_in, edx_in, gap, mutation):
    """The expected return value for one of the two bodies."""
    y_lo = (g_s + g_b - 0x60) & 0xFFFFFFFF
    y_hi = (g_s + g_b - 0x40) & 0xFFFFFFFF

    def signed32(v):
        return v - 0x100000000 if v >= 0x80000000 else v

    # LEA ESI,[origin + gap - 0x20] is the lower edge: both bodies use offsets
    # 0xdf/0xff and 0x113/0x133, so the x window spans [gap-0x20, gap) above origin.
    x_lo = g_a if mutation == "lower_offset_at_origin" else g_a + gap - 0x20
    x_hi = g_a + gap
    x_in_a = x_lo < eax_in < x_hi if mutation != "x_lower_strictness_flipped" \
        else x_lo <= eax_in <= x_hi
    y_in_b = signed32(y_lo) < edx_in < signed32(y_hi) if mutation != "y_upper_strictness_flipped" \
        else signed32(y_lo) <= edx_in <= signed32(y_hi)
    return 1 if x_in_a and y_in_b else 0


def draw(rng):
    """One case: the three globals (x origin on both sides of zero, y origin
    negative, y offset positive)."""
    g_a = rng.randrange(-64, 64)
    g_s = rng.randrange(-64, 0)
    g_b = rng.randrange(0x100, 0x2000)            # keeps the y window signed-safe and small
    return g_a, g_s, g_b


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < len(FUNCS):
        raise SystemExit(f"--count must be at least {len(FUNCS)} (one case per function)")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rng = random.Random(args.seed)
    machine = emu.Emu(str(exe))
    cases = []                                    # (addr, gap, g_a, g_s, g_b, eax_in, edx_in) per case
    for addr, gap in FUNCS:
        for _ in range(args.count // len(FUNCS)):
            g_a, g_s, g_b = draw(rng)
            x_lo = g_a + gap - 0x20
            edges_x = (x_lo - 1, x_lo, x_lo + 1, g_a + gap - 1, g_a + gap, g_a + gap + 1)
            lo32 = (g_s + g_b - 0x60) & 0xFFFFFFFF
            hi32 = (g_s + g_b - 0x40) & 0xFFFFFFFF
            edges_y = (lo32 - 1, lo32, lo32 + 1, hi32 - 1, hi32, hi32 + 1)
            eax_in = rng.choice(edges_x) & 0xFFFFFFFF
            edx_in = rng.choice(edges_y) & 0xFFFFFFFF
            cases.append((addr, gap, g_a, g_s, g_b, eax_in, edx_in))

    def check_one(addr, gap, g_a, g_s, g_b, eax_in, edx_in, mutation):
        machine.w32(G_A, g_a)                     # the globals live in the image's .data
        machine.w32(G_S, g_s)
        machine.w32(G_B, g_b)
        got = machine.call(addr, edx=edx_in, regs={"EAX": eax_in}, limit=10_000) & 0xFFFFFFFF
        want = model(g_a, g_s, g_b, eax_in, edx_in, gap, mutation)
        problems = []
        if got != want:
            problems.append(f"return={got} want={want}")
        return problems

    for number, case in enumerate(cases):
        problems = check_one(*case, None)
        if problems:
            raise SystemExit(f"case {number}: {case}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases across FUN_00489430/FUN_00489480 (in_rect_pair_7a2858)")

    if args.mutation_check:
        for mutation in ("x_lower_strictness_flipped", "lower_offset_at_origin",
                         "y_upper_strictness_flipped"):
            caught = None
            for number, case in enumerate(cases):
                problems = check_one(*case, mutation)
                if problems:
                    caught = (number, case, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, case, problem = caught
            print(f"caught {mutation}: case {number} addr={case[0]:#x} {problem}")


if __name__ == "__main__":
    main()