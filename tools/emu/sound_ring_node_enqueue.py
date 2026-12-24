#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005177b2: Lazily initialize CS 0x881818, allocate node in container 0x72fa14, store ECX at +8.

    cd tools/emu && .venv/bin/python sound_ring_node_enqueue.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005177b2
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005177B2
DAT_INIT = 0x00881830
CS_ADDR = 0x00881818
CONTAINER = 0x0072FA14
ATEXIT_FN = 0x00683824
ATEXIT_CB = 0x0051775A
NODE_CREATE = 0x00517669
IAT_INIT_CS = 0x006CC210
IAT_LEAVE_CS = 0x006CC214
IAT_ENTER_CS = 0x006CC218
STUB_INIT = 0x00401000
STUB_ENTER = 0x00401010
STUB_LEAVE = 0x00401020
CALL_LIMIT = 20000

CLAIMS = (
    "skip_lazy_init",
    "always_init",
    "wrong_atexit_cb",
    "skip_enter_cs",
    "wrong_node_create_args",
    "skip_store_val",
)


def model(inited, val, defect=None):
    events = []
    do_init = (inited == 0)
    if defect == "skip_lazy_init":
        do_init = False
    elif defect == "always_init":
        do_init = True
    if do_init:
        events.append(("init_cs", CS_ADDR))
        cb = 0 if defect == "wrong_atexit_cb" else ATEXIT_CB
        events.append(("atexit", cb))
    new_inited = inited if (defect == "skip_lazy_init" and inited == 0) else 1
    if defect != "skip_enter_cs":
        events.append(("enter_cs", CS_ADDR))
    nc_args = (CONTAINER, 0, 0, 0) if defect == "wrong_node_create_args" else (CONTAINER, 1, 0, 0)
    events.append(("node_create",) + nc_args)
    events.append(("leave_cs", CS_ADDR))
    stored = 0xCAFEBABE if defect == "skip_store_val" else (val & 0xFFFFFFFF)
    return (tuple(events), new_inited, stored)


def fixed_cases():
    return [
        (0, 0x11223344),
        (1, 0x55667788),
        (0, 0),
        (1, 0xFFFFFFFF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((rng.choice([0, 1]), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5177B2)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    node = machine.alloc(0x40)
    machine.w32(IAT_INIT_CS, STUB_INIT)
    machine.w32(IAT_ENTER_CS, STUB_ENTER)
    machine.w32(IAT_LEAVE_CS, STUB_LEAVE)
    events = []

    def on_init(e):
        events.append(("init_cs", e.arg(0)))
        return 0

    def on_atexit(e):
        events.append(("atexit", e.arg(0)))
        return 0

    def on_enter(e):
        events.append(("enter_cs", e.arg(0)))
        return 0

    def on_leave(e):
        events.append(("leave_cs", e.arg(0)))
        return 0

    def on_create(e):
        events.append((
            "node_create",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
        ))
        return node

    machine.hook(STUB_INIT, on_init, 1)
    machine.hook(ATEXIT_FN, on_atexit, 0)
    machine.hook(STUB_ENTER, on_enter, 1)
    machine.hook(STUB_LEAVE, on_leave, 1)
    machine.hook(NODE_CREATE, on_create, 3)

    cases = gen_cases(args.count, args.seed)
    observed = []
    for inited, val in cases:
        events.clear()
        machine.w32(DAT_INIT, inited)
        machine.w32(node + 0x08, 0xCAFEBABE)

        machine.call(FUNC, ecx=val, limit=CALL_LIMIT)
        got = (tuple(events), machine.r32(DAT_INIT), machine.r32(node + 0x08))
        want = model(inited, val)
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
