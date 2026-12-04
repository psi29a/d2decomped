# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004aa0c0 (hotkey slot store) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python hotkey_slot_store.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004aa0c0

FUN_004aa0c0 is a stdcall of RET 0x8 taking two dword stack arguments and an
index in ECX. It writes exactly three dwords, all at the byte offset index * 4
of their array:

    [ECX*4 + 0x7c06c8] := EDX
    [ECX*4 + 0x7c07b8] := arg1 ([ebp+8])
    [ECX*4 + 0x7c0768] := arg2 ([ebp+c])

The three arrays are the hotkey-slot tables of skills.md (slot k's skill id at
0x7c06c8[k]); no bounds check runs, but the harness sticks to the documented
0..15 slot range. The scanner finds a single call, at 0x45e908: that site sits
in a tail block between INT3 padding and FUN_0045e910 that no branch or call
reaches (nothing references onto it either), so the function is dead code;
Ghidra XrefsTo lists nothing for it as well.

The harness preloads each 64-byte array window with a pattern, keeps snapshots
of the gaps between and after the arrays, runs cases with indices at both ends
of the slot range and extreme argument values, then checks: every stored dword
exactly where the model says, the untouched slots still holding their pattern,
and all gap bytes unchanged. Mutants: doubled slot stride, unscaled index,
arg1/arg2 swapped between arrays, and one array's store skipped; each must
fail some case. Globals are restored at exit.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4AA0C0

SKILL_G = 0x7C06C8              # slot k -> [SKILL_G + 4k] := EDX
ITEM2_G = 0x7C0768              # arg2's array
ITEM1_G = 0x7C07B8              # arg1's array
WINDOW = 64                     # bytes preloaded per array (16 slots at stride 4)

BASES = (SKILL_G, ITEM2_G, ITEM1_G)
GAPS = ((SKILL_G + WINDOW, ITEM2_G), (ITEM2_G + WINDOW, ITEM1_G))


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def slots(index_bits, edx_bits, arg1, arg2, mutation):
    """(base, off, want) per store the model expects; None want keeps the pattern."""
    index = index_bits & 0xFFFFFFFF
    off = index * 4
    if mutation == "stride_doubled":                     # bug: each slot spaced by 8 bytes instead of 4
        off *= 2
    if mutation == "index_unscaled":                     # bug: the index used as a byte offset
        off = index
    stores = [(SKILL_G, off, edx_bits)]
    second = arg1 if mutation != "swap_args" else arg2   # bug: arg1/arg2 swap arrays
    third = arg2 if mutation != "swap_args" else arg1
    stores += [(ITEM1_G, off, second), (ITEM2_G, off, third)]
    if mutation == "skip_second_store":                  # bug: arg1's array never written
        stores[1] = (ITEM1_G, off, None)
    return stores


def run_case(machine, index_bits, edx_bits, arg1, arg2, pattern, mutation=None):
    before = {base: bytes(machine.read(base, WINDOW)) for base in BASES}
    gap_blobs = [(addr, bytes(machine.read(addr, b - addr))) for addr, b in GAPS]

    machine.call(ADDR, arg1, arg2, ecx=index_bits, edx=edx_bits & 0xFFFFFFFF, limit=5_000)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{ADDR:08x} did not return within the budget")

    problems = []
    for base, off, want in slots(index_bits, edx_bits, arg1, arg2, mutation):
        got = struct.unpack("<I", bytes(machine.read(base + off, 4)))[0]
        if want is None:
            continue                                     # mutant-only expectation; real code writes here
        if got != (want & 0xFFFFFFFF):
            problems.append(f"[{base:#x}+{off:#x}] {got:#x} want {want & 0xFFFFFFFF:#x}")

    for base, blob in before.items():
        after = bytearray(blob)
        mine = [(off, want) for (b2, off, want) in slots(index_bits, edx_bits, arg1, arg2, mutation)
                if b2 == base and want is not None]
        for off, want in mine:
            after[off:off + 4] = struct.pack("<I", want & 0xFFFFFFFF)
        if bytes(after) != bytes(machine.read(base, WINDOW)):
            problems.append(f"window at {base:#x} has unexpected bytes beyond the stores")
    for addr, blob in gap_blobs:
        if blob != bytes(machine.read(addr, len(blob))):
            problems.append(f"gap region at {addr:#x} was modified")
    return problems


MUTATIONS = ("stride_doubled", "index_unscaled", "swap_args", "skip_second_store")


def draw_cases(rng, count):
    pool = (0, 1, -1 & 0xFFFFFFFF, 0x7FFFFFFF)
    cases = []
    # Fixed cases always run, whatever --count is: nonzero indices (index 0 cannot tell
    # stride_doubled or index_unscaled from the real offset) with all three stored
    # values different, so swapped arrays and skipped stores show too.
    for index, edx, a1, a2 in ((1, 0x11111111, 0x22222222, 0x33333333),
                               (5, 0x44444444, 0x55555555, 0x66666666),
                               (15, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF),
                               (0, 0x01020304, 0x05060708, 0x090A0B0C)):
        pattern = struct.pack("<I", 0xC7A5E3B1 ^ index) * (WINDOW // 4)
        cases.append((index, edx, a1, a2, pattern))
    for _ in range(max(0, count - len(cases))):
        index = rng.choice((0, 1, 15, rng.randrange(2, 16)))
        edx = rng.choice(pool + (rng.randrange(-2**31, 2**31),)) & 0xFFFFFFFF
        a1 = rng.randrange(-2**31, 2**31) & 0xFFFFFFFF
        a2 = rng.randrange(-2**31, 2**31) & 0xFFFFFFFF
        pattern = struct.pack("<I", 0xC7A5E3B1 ^ index) * (WINDOW // 4)
        cases.append((index, edx, a1, a2, pattern))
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
    saved = {base: bytes(machine.read(base, WINDOW)) for base in BASES}
    try:
        cases = draw_cases(rng, args.count)

        for number, case in enumerate(cases):
            index, edx, a1, a2, pattern = case
            machine.mu.mem_write(SKILL_G, pattern)
            machine.mu.mem_write(ITEM2_G, pattern)
            machine.mu.mem_write(ITEM1_G, pattern)
            problems = run_case(machine, index, edx, a1, a2, pattern)
            if problems:
                raise SystemExit(f"case {number}: idx={index} edx={edx:#x} a1={a1:#x} a2={a2:#x}: " + "; ".join(problems))
        print(f"ok: {len(cases)} cases of FUN_004aa0c0 (hotkey_slot_store)")

        if args.mutation_check:
            for mutation in MUTATIONS:
                caught = None
                for number, case in enumerate(cases):
                    index, edx, a1, a2, pattern = case
                    machine.mu.mem_write(SKILL_G, pattern)
                    machine.mu.mem_write(ITEM2_G, pattern)
                    machine.mu.mem_write(ITEM1_G, pattern)
                    problems = run_case(machine, index, edx, a1, a2, pattern, mutation)
                    if problems:
                        caught = (number, problems[0])
                        break
                if caught is None:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught {mutation}: case {caught[0]} {caught[1]}")
    finally:
        for base in BASES:                               # leave the game's data section as found
            machine.mu.mem_write(base, saved[base])


if __name__ == "__main__":
    main()