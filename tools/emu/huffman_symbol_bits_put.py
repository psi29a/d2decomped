#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0041d9e0: Walk adaptive Huffman tree from leaf to root and emit code bits.

    cd tools/emu && .venv/bin/python huffman_symbol_bits_put.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041d9e0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0041D9E0
STORM_BITS_PUT = 0x0041D950
CALL_LIMIT = 20000

CLAIMS = (
    "invert_bit",
    "lsb_first",
    "off_by_one_depth",
    "skip_last_step",
    "wrong_bitwriter",
    "zero_bits",
)


def model(bitwriter, path_bits, defect=None):
    eff_path = path_bits[:-1] if (defect == "skip_last_step" and path_bits) else path_bits
    bits = 0
    nbits = 0
    for is_ne in eff_path:
        bit = (0 if is_ne else 1) if defect == "invert_bit" else (1 if is_ne else 0)
        if defect == "lsb_first":
            bits = (bits | (bit << nbits)) & 0xFFFFFFFF
        else:
            bits = ((bits << 1) | bit) & 0xFFFFFFFF
        nbits += 1
    if defect == "off_by_one_depth":
        nbits += 1
    if defect == "zero_bits":
        bits = 0
    bw = (bitwriter ^ 4) if defect == "wrong_bitwriter" else bitwriter
    return (bw, bits, nbits)


def fixed_cases():
    return [
        (0x1000, 0, []),
        (0x1000, 1, [False]),
        (0x1000, 2, [True]),
        (0x2000, 3, [True, False]),
        (0x2000, 4, [False, True, True]),
        (0x3000, 5, [True, False, True, False, True]),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        bw = rng.randint(0x1000, 0xFFFF0000) & ~3
        sym = rng.randint(0, 15)
        depth = rng.randint(0, 12)
        path = [rng.choice((False, True)) for _ in range(depth)]
        cases.append((bw, sym, path))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x41D9E0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctx = machine.alloc(0x3100)
    nodes = [machine.alloc(0x20) for _ in range(16)]
    node_views = [machine.view("huffman_node", node) for node in nodes]
    recorded = []

    def hook_put(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        recorded.append((ecx, e.arg(0), e.arg(1)))
        return 0

    machine.hook(STORM_BITS_PUT, hook_put, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for bw, sym, path in cases:
        for i in range(len(path) + 1):
            node_views[i].parent = nodes[i + 1] if i < len(path) else 0
            node_views[i].parent_child = 0
        for i, is_ne in enumerate(path):
            child = nodes[i]
            node_views[i + 1].parent_child = (child ^ 0x100) if is_ne else child
        machine.w32(ctx + 0x306C + sym * 4, nodes[0])
        recorded.clear()
        machine.call(FUNC, bw, sym, ecx=ctx, limit=CALL_LIMIT)
        assert len(recorded) == 1
        actuals.append(recorded[0])

    for idx, ((bw, _sym, path), act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(bw, path)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(bw, path, defect=defect)
                for (bw, _sym, path), act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
