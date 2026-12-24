#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00541cd0: Free every inactive monster record on a node's list at +0x0c.

    cd tools/emu && .venv/bin/python inactive_monster_list_clear.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00541cd0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00541CD0
FN_UNLINK_UNIT = 0x0058F350
FN_FREE_AUX = 0x00666130
FN_POOL_FREE = 0x0040B480
SRC_FILE = 0x006E0BC8
CALL_LIMIT = 50000

CLAIMS = (
    "stop_after_first_node",
    "wrong_field20_value",
    "call_aux_when_zero",
    "skip_aux_when_nonzero",
    "wrong_free_line",
    "use_game_instead_of_pool",
)


def fixed_cases():
    # (pool_ptr, [(f20, f24), ...])
    return [
        (0x70001000, []),
        (0x70001000, [(0x1111, 0)]),
        (0x70002000, [(0x2222, 0x55550000)]),
        (0x70003000, [(0x10, 0), (0x20, 0x60000000), (0x30, 0x70000000)]),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = []
    for _ in range(count):
        pool = rng.getrandbits(32)
        n = rng.randint(0, 5)
        recs = [
            (rng.getrandbits(32), 0 if rng.random() < 0.5 else rng.getrandbits(32))
            for _ in range(n)
        ]
        cases.append((pool, recs))
    return cases


def model(game_addr, pool_ptr, recs, rec_addrs, defect=None):
    events = []
    limit = min(1, len(recs)) if defect == "stop_after_first_node" else len(recs)
    pool = game_addr if defect == "use_game_instead_of_pool" else (pool_ptr & 0xFFFFFFFF)
    line = 0x8D if defect == "wrong_free_line" else 0x8C
    for i in range(limit):
        f20, f24 = recs[i]
        r = rec_addrs[i]
        v20 = ((f20 + 1) & 0xFFFFFFFF) if defect == "wrong_field20_value" else (f20 & 0xFFFFFFFF)
        events.append(("unlink", game_addr, v20))
        do_aux = (
            True
            if defect == "call_aux_when_zero"
            else (False if defect == "skip_aux_when_nonzero" else (f24 != 0))
        )
        if do_aux:
            events.append(("free_aux", pool, f24 & 0xFFFFFFFF))
        events.append(("pool_free", pool, r, SRC_FILE, line, 0))
    return tuple(events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x541CD0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    game_buf = machine.alloc(0x40)
    node_buf = machine.alloc(0x20)
    rec_addrs = [machine.alloc(0x60) for _ in range(8)]
    events = []

    def on_unlink(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        events.append(("unlink", ecx, edx))
        return 0

    def on_aux(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        events.append(("free_aux", ecx, edx))
        return 0

    def on_free(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        events.append(("pool_free", ecx, edx, e.arg(0), e.arg(1), e.arg(2)))
        return 0

    machine.hook(FN_UNLINK_UNIT, on_unlink, 0)
    machine.hook(FN_FREE_AUX, on_aux, 0)
    machine.hook(FN_POOL_FREE, on_free, 3)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for pool_ptr, recs in cases:
        events.clear()
        machine.w32(game_buf + 0x1C, pool_ptr)
        machine.w32(node_buf + 0x0C, rec_addrs[0] if recs else 0)
        for i, (f20, f24) in enumerate(recs):
            r = rec_addrs[i]
            machine.w32(r + 0x20, f20)
            machine.w32(r + 0x24, f24)
            machine.w32(r + 0x58, rec_addrs[i + 1] if i + 1 < len(recs) else 0)
        machine.call(FUNC, regs={"eax": node_buf, "ebx": game_buf}, limit=CALL_LIMIT)
        actuals.append(tuple(events))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(game_buf, c[0], c[1], rec_addrs)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(game_buf, c[0], c[1], rec_addrs, defect=defect)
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
