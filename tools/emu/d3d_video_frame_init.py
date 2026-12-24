#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006b9a10: Initialize Direct3D video vertex colors, allocate 0x10000-byte frame, and zero it.

    cd tools/emu && .venv/bin/python d3d_video_frame_init.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b9a10
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006B9A10
FN_ALLOC = 0x0040B380
FN_MEMSET = 0x00681EF0
V_ADDRS = (0x00989760, 0x00989780, 0x009897A0, 0x009897C0)
DAT_FRAME_PTR = 0x009897D0
SRC_FILE = 0x006FC358
ALLOC_SIZE = 0x10000
ALLOC_LINE = 0x38
CALL_LIMIT = 20000

CLAIMS = (
    "skip_fourth_vertex_color",
    "wrong_vertex_color",
    "wrong_alloc_size",
    "wrong_alloc_line",
    "skip_frame_ptr_store",
    "skip_memset_call",
)


def model(init_v, init_ptr, alloc_ret, defect=None):
    color = 0x00000000 if defect == "wrong_vertex_color" else 0xFFFFFFFF
    verts = [color, color, color, init_v[3] if defect == "skip_fourth_vertex_color" else color]
    sz = 0x8000 if defect == "wrong_alloc_size" else ALLOC_SIZE
    line = 0x39 if defect == "wrong_alloc_line" else ALLOC_LINE
    calls = [("alloc", sz, SRC_FILE, line, 0)]
    if defect != "skip_memset_call":
        calls.append(("memset", alloc_ret & 0xFFFFFFFF, 0, ALLOC_SIZE))
    stored_ptr = init_ptr if defect == "skip_frame_ptr_store" else (alloc_ret & 0xFFFFFFFF)
    return (tuple(verts), stored_ptr & 0xFFFFFFFF, tuple(calls))


def fixed_cases():
    return [
        ((0, 0, 0, 0), 0, 0x01000000),
        ((1, 2, 3, 4), 0xDEADBEEF, 0x02000000),
        ((0x11, 0x22, 0x33, 0x44), 0x12345678, 0x03000000),
        ((0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0x1234), 0xCAFEBABE, 0x04000000),
        ((0xAAAAAAAA, 0xBBBBBBBB, 0xCCCCCCCC, 0xDDDDDDDD), 0x55555555, 0x00000000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        init_v = tuple(rng.getrandbits(32) for _ in range(4))
        cases.append((init_v, rng.getrandbits(32), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6B9A10)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"alloc_ret": 0}
    log = []

    def h_alloc(e):
        ecx = e.mu.reg_read(emu.UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = e.mu.reg_read(emu.UC_X86_REG_EDX) & 0xFFFFFFFF
        log.append(("alloc", ecx, edx, e.arg(0), e.arg(1)))
        return state["alloc_ret"]

    def h_memset(e):
        log.append(("memset", e.arg(0), e.arg(1), e.arg(2)))
        return e.arg(0)

    machine.hook(FN_ALLOC, h_alloc, 2)
    machine.hook(FN_MEMSET, h_memset, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for init_v, init_ptr, alloc_ret in cases:
        log.clear()
        state["alloc_ret"] = alloc_ret & 0xFFFFFFFF
        for addr, val in zip(V_ADDRS, init_v, strict=True):
            machine.w32(addr, val & 0xFFFFFFFF)
        machine.w32(DAT_FRAME_PTR, init_ptr & 0xFFFFFFFF)
        machine.call(FUNC, limit=CALL_LIMIT)
        verts = tuple(machine.r32(a) for a in V_ADDRS)
        stored_ptr = machine.r32(DAT_FRAME_PTR)
        actuals.append((verts, stored_ptr, tuple(log)))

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
