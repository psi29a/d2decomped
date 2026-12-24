#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045e370: Packet 0x50 quest-special handler forwarding a 15-byte stack copy to FUN_004b9210.

    cd tools/emu && .venv/bin/python pkt50_quest_special_handler.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045e370
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0045E370
CALLEE = 0x004B9210
CALL_LIMIT = 20000

CLAIMS = (
    "truncate_14_bytes",
    "truncate_12_bytes",
    "truncate_8_bytes",
    "pass_original_ptr",
    "ignore_callee_return",
    "corrupt_first_dword",
)


def model(pkt, callee_ret, defect=None):
    copied = bytearray(pkt)
    if defect == "truncate_14_bytes":
        copied[14] = 0
    elif defect == "truncate_12_bytes":
        copied[12:15] = b"\x00\x00\x00"
    elif defect == "truncate_8_bytes":
        copied[8:15] = b"\x00" * 7
    elif defect == "corrupt_first_dword":
        copied[0] ^= 0xFF
    is_copy = False if defect == "pass_original_ptr" else True
    ret = 0 if defect == "ignore_callee_return" else (callee_ret & 0xFFFFFFFF)
    return (ret, (is_copy, bytes(copied)))


def fixed_cases():
    return [
        (bytes([0x50, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 0xDD]), 0),
        (bytes(range(0x50, 0x50 + 15)), 1),
        (bytes([0xAA] * 15), 0x13579BDF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        pkt = bytes(rng.getrandbits(8) for _ in range(15))
        cases.append((pkt, rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x45E370)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pkt_buf = machine.alloc(0x20)
    state = {"ret": 0, "call": None}

    def h_callee(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        state["call"] = (ecx != pkt_buf, e.read(ecx, 15))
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
