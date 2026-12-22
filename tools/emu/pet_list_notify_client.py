#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00574410: Per-client callback resolving client via FUN_005531c0 and calling scmd_pet_list_7a.

    cd tools/emu && .venv/bin/python pet_list_notify_client.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00574410
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00574410
RESOLVE_CLIENT = 0x005531C0
SCMD_PET_LIST = 0x0053CB30
TAG_ADDR = 0x006E15D8
LINE_ARG = 0x43
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_tag_arg",
    "wrong_line_arg",
    "nonzero_dl",
    "swap_field0_fieldc",
    "no_word_zext",
    "ignore_return",
)


def model(ctx, f00, f04, f08, f0c, client_ptr, scmd_ret, defect=None):
    tag = TAG_ADDR + 1 if defect == "wrong_tag_arg" else TAG_ADDR
    line = LINE_ARG + 1 if defect == "wrong_line_arg" else LINE_ARG
    resolve_ev = (ctx & 0xFFFFFFFF, tag, line)

    dl = 1 if defect == "nonzero_dl" else 0
    a0, a1 = (f00 & 0xFFFFFFFF, f0c & 0xFFFFFFFF) if defect == "swap_field0_fieldc" else (f0c & 0xFFFFFFFF, f00 & 0xFFFFFFFF)
    a3 = (f08 & 0xFFFFFFFF) if defect == "no_word_zext" else (f08 & 0xFFFF)
    scmd_ev = (client_ptr & 0xFFFFFFFF, dl, a0, a1, f04 & 0xFFFFFFFF, a3)
    ret = 0 if defect == "ignore_return" else (scmd_ret & 0xFFFFFFFF)
    return (ret, resolve_ev, scmd_ev)


def fixed_cases():
    return [
        (0x1000, 1, 2, 0xFFFF0003, 4, 0x5000, 0x99),
        (0x2000, 0x11, 0x22, 0xABCD1234, 0x44, 0x6000, 0),
        (0x3000, 0xAA, 0xBB, 0x00010000, 0xCC, 0x7000, 1),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x574410)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    blk = machine.alloc(0x20)
    state = {"client": 0, "ret": 0, "resolve": None, "scmd": None}

    def h_resolve(e):
        state["resolve"] = (
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
        )
        return state["client"]

    def h_scmd(e):
        state["scmd"] = (
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX) & 0xFF,
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
        )
        return state["ret"]

    machine.hook(RESOLVE_CLIENT, h_resolve, 1)
    machine.hook(SCMD_PET_LIST, h_scmd, 4)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for ctx, f00, f04, f08, f0c, client_ptr, scmd_ret in cases:
        machine.w32(blk + 0x00, f00)
        machine.w32(blk + 0x04, f04)
        machine.w32(blk + 0x08, f08)
        machine.w32(blk + 0x0C, f0c)
        state["client"] = client_ptr
        state["ret"] = scmd_ret
        state["resolve"] = None
        state["scmd"] = None
        eax = machine.call(FUNC, blk, edx=ctx, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, state["resolve"], state["scmd"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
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
