#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00418f90: Allocate Storm SFile .?AUEVENTREC@@ node and optionally link into list.

    cd tools/emu && .venv/bin/python sfile_eventrec_new.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00418f90
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00418F90
SMEM_ALLOC = 0x00413020
LIST_INSERT = 0x00417C70
TAG_PTR = 0x007083D8
BASE_SIZE = 0xC
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_base_size",
    "wrong_tag_ptr",
    "omit_flag_8",
    "skip_zero_links",
    "skip_insert_when_mode_nz",
    "wrong_return_val",
)


def model(link_mode, extra, flags, alloc_ok, defect=None):
    sz = (extra + (BASE_SIZE + 4 if defect == "wrong_base_size" else BASE_SIZE)) & 0xFFFFFFFF
    tag = 0 if defect == "wrong_tag_ptr" else TAG_PTR
    fl = (flags & 0xFFFFFFFF) if defect == "omit_flag_8" else ((flags | 8) & 0xFFFFFFFF)
    events = [("alloc", sz, tag, 0xFFFFFFFE, fl)]
    n0, n4 = (0xDEAD, 0xBEEF)
    if alloc_ok and defect != "skip_zero_links":
        n0, n4 = 0, 0
    if link_mode != 0 and defect != "skip_insert_when_mode_nz":
        events.append(("insert", 1 if alloc_ok else 0, link_mode & 0xFFFFFFFF, 0))
    ret_tag = 0 if defect == "wrong_return_val" else (1 if alloc_ok else 0)
    return (tuple(events), n0, n4, ret_tag)


def fixed_cases():
    return [
        (0, 0, 0, True),
        (1, 0x10, 0, True),
        (2, 0x20, 0x10, True),
        (0, 0x30, 0x04, False),
        (3, 0x40, 0x08, False),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice([0, 1, 2, rng.randint(1, 10)]),
            rng.randint(0, 0x400),
            rng.randint(0, 0xFF),
            rng.choice([True, True, False]),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x00418F90)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    lst = machine.alloc(0x40)
    node = machine.alloc(0x80)
    state = {"events": [], "alloc_ok": True}

    def on_alloc(e):
        state["events"].append(("alloc", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return node if state["alloc_ok"] else 0

    def on_insert(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == lst
        ntag = 1 if e.arg(0) == node else 0
        state["events"].append(("insert", ntag, e.arg(1), e.arg(2)))
        return 0

    machine.hook(SMEM_ALLOC, on_alloc, 4)
    machine.hook(LIST_INSERT, on_insert, 3)

    cases = gen_cases(args.count, args.seed)
    observed = []
    for link_mode, extra, flags, alloc_ok in cases:
        state["events"].clear()
        state["alloc_ok"] = alloc_ok
        machine.w32(node + 0x00, 0xDEAD)
        machine.w32(node + 0x04, 0xBEEF)

        ret = machine.call(FUNC, link_mode, extra, flags, ecx=lst, limit=CALL_LIMIT)
        got = (
            tuple(state["events"]),
            machine.r32(node + 0x00),
            machine.r32(node + 0x04),
            1 if ret == node else (0 if ret == 0 else ret),
        )
        want = model(link_mode, extra, flags, alloc_ok)
        assert got == want, f"mismatch: {got} != {want}"
        observed.append(got)

    print(f"OK: {len(cases)} cases matched FUN_{FUNC:08x}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*case, defect=claim) != obs
                for case, obs in zip(cases, observed)
            )
            assert caught, f"mutation {claim} was not caught"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
