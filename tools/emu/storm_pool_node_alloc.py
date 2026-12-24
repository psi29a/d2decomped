#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0041eed0: Allocate and link a 0x18-byte node from a Storm pool.

    cd tools/emu && .venv/bin/python storm_pool_node_alloc.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041eed0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0041EED0
FN_LINK = 0x0041ED90
CALL_LIMIT = 20000

CLAIMS = (
    "always_alloc_from_array",
    "treat_negative_as_free_node",
    "wrong_node_stride",
    "dont_increment_count",
    "wrong_list_offset",
    "omit_zero_field14",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def fixed_cases():
    # (use_free_mode, init_count, link_arg, init10, init14)
    # use_free_mode: "pos" -> valid positive addr, "zero" -> 0, "neg" -> 0x80000000
    return [
        ("pos", 3, 0x11112222, 0xAAAA, 0xBBBB),
        ("zero", 0, 0x33334444, 0xCCCC, 0xDDDD),
        ("zero", 5, 0x55556666, 0xEEEE, 0xFFFF),
        ("neg", 2, 0x77778888, 0x1234, 0x5678),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.choice(("pos", "zero", "neg")),
            rng.randint(0, 10),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(pool_addr, free_node, mode, init_count, link_arg, init10, init14, defect=None):
    slot_val = free_node if mode == "pos" else (0 if mode == "zero" else 0x80000000)
    if defect == "always_alloc_from_array":
        use_free = False
    elif defect == "treat_negative_as_free_node":
        use_free = slot_val != 0
    else:
        use_free = s32(slot_val) > 0
    if use_free:
        node = slot_val & 0xFFFFFFFF
        new_count = init_count & 0xFFFFFFFF
    else:
        stride = 0x10 if defect == "wrong_node_stride" else 0x18
        node = (pool_addr + 8 + init_count * stride) & 0xFFFFFFFF
        new_count = (init_count if defect == "dont_increment_count" else init_count + 1) & 0xFFFFFFFF
    list_off = 0x3058 if defect == "wrong_list_offset" else 0x305C
    call = ((pool_addr + list_off) & 0xFFFFFFFF, node, link_arg & 0xFFFFFFFF, 0)
    f10 = 0
    f14 = (init14 & 0xFFFFFFFF) if defect == "omit_zero_field14" else 0
    return (node, new_count, f10, f14, call)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x41EED0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pool = machine.alloc(0x3100)
    free_node = machine.alloc(0x20)
    assert s32(free_node) > 0
    calls = []

    def on_link(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        calls.append((ecx, e.arg(0), e.arg(1), e.arg(2)))
        return 0

    machine.hook(FN_LINK, on_link, 3)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for mode, init_count, link_arg, init10, init14 in cases:
        calls.clear()
        slot_val = free_node if mode == "pos" else (0 if mode == "zero" else 0x80000000)
        machine.w32(pool + 0x3058, slot_val)
        machine.w32(pool + 0x3068, init_count)
        target = free_node if mode == "pos" else (pool + 8 + init_count * 0x18)
        machine.w32(target + 0x10, init10)
        machine.w32(target + 0x14, init14)
        eax = machine.call(FUNC, link_arg, ecx=pool, limit=CALL_LIMIT)
        node = eax & 0xFFFFFFFF
        actuals.append((
            node,
            machine.r32(pool + 0x3068),
            machine.r32(node + 0x10),
            machine.r32(node + 0x14),
            calls[0],
        ))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(pool, free_node, *c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(pool, free_node, *c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
