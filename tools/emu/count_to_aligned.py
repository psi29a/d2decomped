# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004119b0 (count_to_aligned) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python count_to_aligned.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004119b0

FUN_004119b0 takes a count in ECX, two output pointers in EDX and ESI and two
pointers on the stack (a `ret 0x8` helper); it is fully self-contained apart
from the two globals at 0x776cbc and 0x7784c4 that gate its flags. It stores
f1 = ([0x776cbc] != 0 or count unsigned > 0xfe87) at [EDX], then f2 =
([0x7784c4] != 0 and f1 == 0) at [ESI], sets base = (4 if f1 else count) + 8
+ 2*f2, rounds base up to a multiple of 8 into the first stack pointer and
writes rounded - base (the slack, 0..7) to the second. EAX ends holding that slack. Callers are
FUN_00412080, FUN_004121d0 and FUN_00412ba0.

Only the two global values matter beyond count: each is compared with 0, so
every zero/non-zero combination is drawn, with counts at the unsigned
threshold (0xfe86..0xfe89) and counts near 2^32, which check the unsigned
compare and the count replaced by 4 (rounding cannot wrap: with f1 set f2 is 0 and base
is 12, with f1 clear it is at most 0xfe91).
`--mutation-check` plants plausible off-by-ones and condition flips.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4119B0
G1, G2 = 0x776CBC, 0x7784C4          # the two gating globals

GUARD = 8                            # pads around the four output slots
OFF_F1 = GUARD                       # f1, f2, rounded base and slack (u32 each)
OFF_F2 = OFF_F1 + 4
OFF_RND = OFF_F2 + 4
OFF_SLC = OFF_RND + 4
SIZE = OFF_SLC + 4 + GUARD

PAD = b"\x5c"


def model(g1, g2, count, mutation):
    """The expected (f1, f2, rounded, slack) for FUN_004119b0."""
    if mutation == "global1_ignored":              # bug: only the count gates f1
        f1 = 1 if count > 0xFE87 else 0
    elif mutation == "threshold_off_by_one":       # bug: >= instead of >
        f1 = 1 if g1 != 0 or count >= 0xFE87 else 0
    else:
        f1 = 1 if g1 != 0 or count > 0xFE87 else 0
    if mutation == "f2_ignores_f1":                # bug: the count does not gate f2
        f2 = 1 if g2 != 0 else 0
    else:
        f2 = 1 if g2 != 0 and f1 == 0 else 0
    base_count = count if mutation == "flag1_no_ecx4" else (4 if f1 else count)
    add = {"delta_not_doubled": f2}.get(mutation, 2 * f2)
    base = (base_count + 8 + add) & 0xFFFFFFFF
    if mutation == "align_rounds_down":            # bug: rounds down instead of up
        rounded = (base - (base & 7)) & 0xFFFFFFFF
    else:
        rounded = (base + ((-base) & 7)) & 0xFFFFFFFF
    # Mask to u32 so the slack_sign_swapped mutant's negative result compares.
    slack = ((rounded - base) if mutation != "slack_sign_swapped"
             else (base - rounded)) & 0xFFFFFFFF
    return f1, f2, rounded, slack


def draw(rng):
    """One case: global booleans plus a count from the boundary set or random."""
    g1 = rng.choice((0, rng.randrange(1, 0x100)))   # only nonzero-ness is observable
    g2 = rng.choice((0, rng.randrange(1, 0x100)))
    if rng.random() < 0.2:
        count = rng.choice((0, 1, 3, 4, 5, 0xFE86, 0xFE87, 0xFE88, 0xFE89))
    elif rng.random() < 0.1:
        count = rng.randrange(0xFFFFFF00, 0x100000000)   # unsigned compare: f1 set, count -> 4
    else:
        count = rng.randrange(0x100000000)
    return g1, g2, count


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

    def check_one(g1, g2, count, mutation):
        # The globals are the image's own .data; give each case its values.
        machine.w32(G1, g1)
        machine.w32(G2, g2)
        buf = machine.alloc(SIZE)
        world = bytearray(PAD * SIZE)
        f1p, f2p, rndp, slcp = (buf + OFF_F1, buf + OFF_F2, buf + OFF_RND, buf + OFF_SLC)
        want_f1, want_f2, want_rnd, want_slc = model(g1, g2, count, mutation)
        machine.mu.mem_write(buf, bytes(world))
        got = machine.call(ADDR, rndp, slcp, ecx=count & 0xFFFFFFFF, edx=f1p,
                           regs={"ESI": f2p}, limit=10_000)
        after = bytes(machine.read(buf + OFF_F1, 16))
        want_img = struct.pack("<IIII", want_f1, want_f2, want_rnd, want_slc)
        problems = []
        if after != want_img:
            index = next(i for i, (g, w) in enumerate(zip(after, want_img)) if g != w)
            problems.append(f"outputs differ at slot byte {index} "
                            f"(want={want_img[index]:#x}, got={after[index]:#x})")
        if got != want_slc:
            problems.append(f"EAX={got & 0xFFFFFFFF:x} want={want_slc:x}")
        return problems

    for number, (g1, g2, count) in enumerate(cases):
        problems = check_one(g1, g2, count, None)
        if problems:
            raise SystemExit(f"case {number}: g1={g1:x} g2={g2:x} n={count:x}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_004119b0 (count_to_aligned)")

    if args.mutation_check:
        for mutation in ("global1_ignored", "threshold_off_by_one", "f2_ignores_f1",
                         "flag1_no_ecx4", "delta_not_doubled", "align_rounds_down",
                         "slack_sign_swapped"):
            caught = None
            for number, (g1, g2, count) in enumerate(cases):
                problems = check_one(g1, g2, count, mutation)
                if problems:
                    caught = (number, g1, g2, count, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, g1, g2, count, problem = caught
            print(f"caught {mutation}: case {number} g1={g1:x} g2={g2:x} n={count:x} {problem}")


if __name__ == "__main__":
    main()