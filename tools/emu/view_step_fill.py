# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f7e70 (view_step_fill) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python view_step_fill.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f7e70

FUN_004f7e70 takes no arguments and fills dwords starting at DAT_007c97a8 up to
DAT_007ca318 (an immediate bound in the CMP, since 0x7ca318 - 0x7c97a8 = 0xb70
is a whole number of dwords, exactly 732 stores run). It reads the pitch from
[0x7d544c] and seeds ECX with -32 times that pitch (NEG then SHL 0x5). Each
iteration stores ECX at the running address EAX, adds 4 to EAX and one pitch to
ECX, and loops while EAX stays below the bound. The body therefore writes the
arithmetic progression -32p, -31p, ... through DAT_007c97a8 upward, one dword
per slot, and RET returns 0x7ca318. The only caller is FUN_004f8de0 at
0x4f8e18, which has just stored a value into [0x7d544c].

The harness pre-fills all 732 slots of DAT_007c97a8..DAT_007ca314 with a
distinct pattern per slot and compares every slot afterwards. Draws vary the
pitch over small values, zero and negatives so that -32p wraps visibly.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4F7E70

BASE_G = 0x7C97A8                       # first slot the progression fills
PITCH_G = 0x7D544C                      # the pitch source [0x7d544c]
MASK = 0xFFFFFFFF


def sentinel(word):
    return 0xC0DE0000 | (word << 8) | word


BOUND = 0x7CA318                        # immediate bound in the CMP EAX,[...]
SLOT_COUNT = (BOUND - BASE_G) // 4      # 732 dwords


def model(pitch_in, mutation):
    """(writes, final_eax) for FUN_004f7e70; writes maps address -> value."""
    ecx_val = ((-pitch_in) << 5 if mutation != "shift_is_four"
               else (-pitch_in) << 4) & MASK        # NEG then SHL (SHL mutant: 0x4)
    eax = BASE_G
    writes = {}
    step = pitch_in & MASK
    first = True
    while True:
        if not (first and mutation == "first_store_skipped"):
            writes[eax] = ecx_val
        first = False
        eax = (eax + 4) & MASK
        if mutation != "step_add_missing":
            ecx_val = (ecx_val + step) & MASK       # ADD ECX,EDX
        if not eax < BOUND:                         # CMP EAX,0x7ca318; JL
            break
    return writes, eax


def draw(rng):
    """One case; small pitches, zero and negatives so -32p wraps visibly."""
    return rng.choice([-1, -2, 1, 2, 4, -4, 62, -62, 0] + [rng.randrange(MASK)]) \
        & MASK


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=500)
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

    def check_one(pitch_in, mutation):
        machine.w32(PITCH_G, pitch_in)              # the only input is image-internal
        for word in range(SLOT_COUNT):              # a distinct sentinel per slot
            machine.w32(BASE_G + 4 * word, sentinel(word))
        got = machine.call(ADDR, limit=10_000) & MASK
        writes, want_eax = model(pitch_in, mutation)
        problems = []
        for word in range(SLOT_COUNT):
            address = BASE_G + 4 * word
            after = machine.r32(address)
            if after != writes.get(address, sentinel(word)):
                problems.append(f"{address:#x}={after:#x} "
                                f"want={writes.get(address, sentinel(word)):#x}")
        if got != want_eax:
            problems.append(f"EAX={got:#x} want={want_eax:#x}")
        return problems

    for number, case in enumerate(cases):
        problems = check_one(case, None)
        if problems:
            raise SystemExit(f"case {number}: pitch=0x{case:08x} "
                             f"{'; '.join(problems[:3])}")
    print(f"ok: {args.count} cases of FUN_004f7e70 (view_step_fill)")

    if args.mutation_check:
        for mutation in ("first_store_skipped", "step_add_missing",
                         "shift_is_four"):
            rng = random.Random(args.seed + 977)
            caught = False
            for case in [draw(rng) for _ in range(args.count * 4)]:
                problems = check_one(case, mutation)
                if problems:
                    print(f"caught {mutation}: pitch=0x{case:08x} {problems[0]}")
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutation {mutation} produced no divergence")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())