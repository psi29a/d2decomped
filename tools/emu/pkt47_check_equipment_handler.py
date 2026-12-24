#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045e2a0: Packet 0x47 check-equipment handler forwarding an 11-byte stack copy to FUN_004c1bc0.

    cd tools/emu && .venv/bin/python pkt47_check_equipment_handler.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045e2a0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0045E2A0
CALLEE = 0x004C1BC0
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_edx_arg",
    "truncate_10_bytes",
    "truncate_8_bytes",
    "pass_original_ptr",
    "ignore_callee_return",
    "corrupt_first_dword",
)


def model(pkt, callee_ret, defect=None):
    copied = bytearray(pkt)
    if defect == "truncate_10_bytes":
        copied[10] = 0
    elif defect == "truncate_8_bytes":
        copied[8:11] = b"\x00\x00\x00"
    elif defect == "corrupt_first_dword":
        copied[0] ^= 0xFF
    edx = 0 if defect == "wrong_edx_arg" else 1
    is_copy = False if defect == "pass_original_ptr" else True
    ret = 0 if defect == "ignore_callee_return" else (callee_ret & 0xFFFFFFFF)
    return (ret, (is_copy, edx, bytes(copied)))


def fixed_cases():
    return [
        (bytes([0x47, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0xAB]), 0),
        (bytes([0x47, 0xFF, 0xEE, 0xDD, 0xCC, 0xBB, 0xAA, 0x99, 0x88, 0x77, 0x66]), 1),
        (bytes([0x47, 0, 0, 0, 0, 0, 0, 0, 0x12, 0x34, 0x56]), 0x12345678),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        pkt = bytes(rng.getrandbits(8) for _ in range(11))
        cases.append((pkt, rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x45E2A0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pkt_buf = machine.alloc(0x20)
    state = {"ret": 0, "call": None}

    def h_callee(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["call"] = (ecx != pkt_buf, edx, e.read(ecx, 11))
        return state["ret"]

    machine.hook(CALLEE, h_callee, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for pkt, ret_val in cases:
        machine.mu.mem_write(pkt_buf, pkt)
        state["ret"] = ret_val
        state["call"] = None
        eax = machine.call(FUNC, ecx=pkt_buf, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, state["call"]))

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
