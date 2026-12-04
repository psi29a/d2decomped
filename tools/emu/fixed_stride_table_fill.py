# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0040eb90 (fixed_stride_table_fill) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python fixed_stride_table_fill.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040eb90

FUN_0040eb90 fills a caller table with pointers to records of the same
absolute stride starting at 0x75d340. ECX is the destination (dword entries),
EDX the entry count; plain `RET`, and EAX comes back with min(count, 20). The
loop (0x40eba0..0x40ebbc) stores dst[i] = 0x75d340 + i*0x104 while the byte
offset counter stays below 0x1450 — 0x1450 / 0x104 is exactly 20, so at most
20 entries are written regardless of the count — and stops early on a count of
zero (JBE before any push). Only caller FUN_00407a80 at 0x407d8d, which passes
a stack table with EDX = 0x15. The oracle pattern-fills the destination and
requires the whole image plus EAX to match the model for each case.
`--mutation-check` plants one defect at a time and requires each of them to be
caught.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x40EB90
GUARD = 16           # guards around the destination table, so stray writes are visible
SLOTS = 40           # dwords of destination; counts stay below this

BASE = 0x75D340      # absolute record base of every stored pointer
STRIDE = 0x104       # per-entry advance of both the pointer and the offset counter
LIMIT_OFF = 0x1450   # the offset counter must stay below this (exactly 20 entries)

PAD = b"\xab"


def model(dst_img, count, mutation):
    """The expected (destination image, EAX) for FUN_0040eb90."""
    out = bytearray(dst_img)
    base = BASE + STRIDE if mutation == "base_offset" else BASE          # bug: wrong base
    stride_v = STRIDE + 1 if mutation == "stride_wrong" else STRIDE      # bug: wrong pointer advance
    limit = LIMIT_OFF + STRIDE if mutation == "off_by_one_cap" else LIMIT_OFF

    i = 0
    edi = 0
    if count != 0 or mutation == "zero_count_one_store":                 # bug: JBE guard skipped
        while True:
            if edi >= limit:                                             # CMP EDI,0x1450; JNC
                break
            struct.pack_into("<I", out, 4 * i, (base + i * stride_v) & 0xFFFFFFFF)
            i += 1                                                       # ADD EAX,1
            edi += STRIDE                                                # ADD EDI,0x104
            if not (i < count):                                          # CMP EAX,EDX; JC at the bottom
                break
    return bytes(out), i & 0xFFFFFFFF


def fixed_cases():
    """Counts around zero, below the cap, on the cap boundary and past it."""
    counts = [0, 1, 2, 3, 18, 19, 20, 21, 22, 37, 38]
    return [(c,) for c in counts]


def random_cases(rng, n):
    return [(rng.choice([0, rng.randint(1, 39)]),) for _ in range(n)]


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

    def run_case(case):
        count = case[0]
        image = PAD * GUARD + b"\x00" * (4 * SLOTS) + PAD * 2 * GUARD
        buf = machine.alloc(len(image))
        machine.mu.mem_write(buf, image)
        eax = machine.call(ADDR, edx=count & 0xFFFFFFFF, regs={"ECX": buf + GUARD},
                           limit=1_000_000)
        return image, eax, bytearray(machine.read(buf, len(image)))

    def check_one(case, mutation):
        image, got, after = run_case(case)
        region_lo, region_hi = GUARD, GUARD + 4 * SLOTS
        want_tbl, want_ret = model(image[region_lo:region_hi], case[0], mutation)
        problems = []
        if bytes(after[:GUARD]) != image[:GUARD] or bytes(after[-2 * GUARD:]) != image[-2 * GUARD:]:
            problems.append("guard regions changed")
        elif bytes(after[region_lo:region_hi]) != want_tbl:
            index = next(i for i, (g, w) in enumerate(zip(bytes(after[region_lo:region_hi]),
                                                           want_tbl)) if g != w)
            problems.append(f"table differs at entry {index // 4} byte {index % 4} "
                            f"(want={want_tbl[index]:#x}, got={bytes(after[region_lo:region_hi])[index]:#x})")
        if got != want_ret:
            problems.append(f"EAX={got & 0xFFFFFFFF:x} want={want_ret:x}")
        return problems

    for number, case in enumerate(cases):
        problems = check_one(case, None)
        if problems:
            raise SystemExit(f"case {number} count={case[0]}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_0040eb90 (fixed_stride_table_fill)")

    if args.mutation_check:
        for mutation in ("base_offset", "stride_wrong", "off_by_one_cap",
                         "zero_count_one_store"):
            caught = None
            for number, case in enumerate(cases):
                problems = check_one(case, mutation)
                if problems:
                    caught = (number, case[0], problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, count, problem = caught
            print(f"caught {mutation}: case {number} count={count} {problem}")


if __name__ == "__main__":
    main()