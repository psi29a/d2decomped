# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049a060 (copy seven dwords) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python copy_seven_dwords.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049a060

FUN_0049a060 takes a destination in EAX and stores seven dwords into it, then
returns EAX unchanged (RET 0x14):

    [EAX+0] = ECX        [EAX+4]  = EDX       [EAX+8]  = [ebp+8]
    [EAX+0xc] = [ebp+c]  [EAX+0x10] = [ebp+0x10]       [EAX+0x14] = [ebp+0x14]
    [EAX+0x18] = [ebp+0x18]

Nothing else is written. The code and dword scanner and Ghidra XrefsTo find no
callers, so the doc notes it stands alone; the harness only checks the block.

Every source dword in a case differs from its neighbours and includes signed
extremes, so order-swapping mutants are visible. Both output and everything
around the destination (before the 0x1c bytes and after) must be untouched.
Mutants: skip each of two stores, swap the first pair, read the first stack
dword one slot late; each must fail some case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x49A060

BLOCK = 0x1C                    # 7 dwords written
GUARD = 0x20                    # untouched bytes on each side


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def model(src, mutation):
    """src: (ecx_bits, edx_bits, a1..a5). Returns the seven dwords."""
    ecx, edx, s = src[0], src[1], list(src[2:7])
    out = [ecx, edx] + s
    if mutation == "skip_store_ecx":                # bug: first store never happens
        out[0] = None
    if mutation == "swap_first_pair":               # bug: ECX and EDX swap places
        out[0], out[1] = out[1], out[0]
    if mutation == "stack_shift":                   # bug: stack args read one dword late
        out[2:] = s[:4] + [s[0]]                    # slot +8 sees arg2, ..., slot +0x14 sees arg1
    if mutation == "skip_store_last":               # bug: last store never happens
        out[6] = None
    return out


MUTATIONS = ("skip_store_ecx", "swap_first_pair", "stack_shift", "skip_store_last")


def run_case(machine, src, junk_word, mutation):
    want = model(src, mutation)
    dst = machine.alloc(BLOCK + 3 * GUARD, zero=True) + GUARD   # pad below so the guard is mapped
    region = struct.pack("<" + "I" * ((BLOCK + 2 * GUARD) // 4),
                         *[junk_word ^ i for i in range((BLOCK + 2 * GUARD) // 4)])
    machine.mu.mem_write(dst - GUARD, region)           # junk over guards and block alike
    before = bytes(machine.read(dst, BLOCK))

    try:
        result = machine.call(ADDR, *src[2:7], ecx=src[0], edx=src[1], regs={"EAX": dst}, limit=5_000)
        if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{ADDR:08x} did not return within the budget")
    except RuntimeError as exc:      # Emu.call turns a unicorn fault into RuntimeError
        return [f"call faulted: {exc}"]

    got_words = struct.unpack("<7I", bytes(machine.read(dst, BLOCK)))
    junk_words = struct.unpack("<7I", before)
    problems = []
    for k, v in enumerate(want):
        target = (v & 0xFFFFFFFF) if v is not None else junk_words[k]
        if got_words[k] != target:
            problems.append(f"[EAX+{k*4:#x}]: {got_words[k]:#x} want {target:#x}")
    if bytes(machine.read(dst - GUARD, GUARD)) != region[:GUARD]:
        problems.append("guard before the block was modified")
    if bytes(machine.read(dst + BLOCK, GUARD)) != region[GUARD + BLOCK:GUARD + BLOCK + GUARD]:
        problems.append("guard after the block was modified")
    if result & 0xFFFFFFFF != dst:
        problems.append(f"return {result:#x} want EAX unchanged ({dst:#x})")
    return problems


def draw_cases(rng, count):
    extremes = (0, -1, 1, -2, 0x7FFFFFFF, -0x80000000)
    cases = []
    # Fixed cases first: every extreme sits in a different slot, with a distinct seventh value.
    for shift in range(7):
        ring = list(extremes) + [12345]
        src = tuple(ring[(i + shift) % 7] for i in range(7))
        cases.append([v & 0xFFFFFFFF for v in src])
    while len(cases) < count:
        # Each element picks its own pool, so extremes mix with ordinary values
        # while all seven stay distinct (swaps stay visible).
        src = tuple(rng.choice(extremes) if rng.random() < 0.3 else rng.randrange(-1000, 1000)
                    for _ in range(7))
        if len(set(src)) == 7:
            cases.append([v & 0xFFFFFFFF for v in src])
    return cases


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
    cases = draw_cases(rng, args.count)

    for number, case in enumerate(cases):
        problems = run_case(machine, case, 0xA5A50000, None)
        if problems:
            hexed = [f"{v:#x}" for v in case]
            raise SystemExit(f"case {number}: src={hexed}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_0049a060 (copy_seven_dwords)")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = None
            for number, case in enumerate(cases):
                problems = run_case(machine, case, 0xA5A50000, mutation)
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: case {caught[0]} {caught[1]}")


if __name__ == "__main__":
    main()