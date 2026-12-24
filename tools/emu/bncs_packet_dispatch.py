#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00521b00: Dispatch BNCS packet id < 0x5e through table 0x72ffb0.

    cd tools/emu && .venv/bin/python bncs_packet_dispatch.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00521b00
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00521B00
TABLE = 0x0072FFB0
SEEN = 0x00882128
MAX_ID = 0x5E
HANDLER_STUB = 0x00521B80
CALL_LIMIT = 20000

CLAIMS = (
    "allow_id_5e",
    "reject_id_5d",
    "skip_null_handler_check",
    "swap_handler_args",
    "skip_seen_flag_write",
    "return_zero_on_handler",
)


def model(pkt_id, data_ptr, length, has_handler, handler_ret, seen_before, defect=None):
    pid = pkt_id & 0xFF
    limit = MAX_ID + 1 if defect == "allow_id_5e" else (MAX_ID - 1 if defect == "reject_id_5d" else MAX_ID)
    if pid >= limit:
        return (0, seen_before, ())
    events = []
    ret = 0
    if has_handler or defect == "skip_null_handler_check":
        c_arg, d_arg = (length, data_ptr) if defect == "swap_handler_args" else (data_ptr, length)
        events.append(("handler", c_arg, d_arg))
        ret = 0 if defect == "return_zero_on_handler" else handler_ret
    seen_after = seen_before if defect == "skip_seen_flag_write" else 1
    return (ret, seen_after, tuple(events))


def fixed_cases():
    return [
        (0x00, 0x1000, 0x20, True, 0x11, 0),
        (0x01, 0x2000, 0x30, False, 0x22, 0),
        (0x5D, 0x3000, 0x40, True, 0x33, 0),
        (0x5E, 0x4000, 0x50, True, 0x44, 0),
        (0xFF, 0x5000, 0x60, True, 0x55, 7),
        (0x25, 0x6000, 0x70, False, 0x66, 9),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        pid = rng.choice((0, 1, 0x5C, 0x5D, 0x5E, 0x5F, rng.randrange(256)))
        data_ptr = rng.getrandbits(32)
        length = rng.getrandbits(32)
        has_handler = rng.choice((False, True))
        handler_ret = rng.getrandbits(32)
        seen_before = rng.choice((0, 1, 7))
        cases.append((pid, data_ptr, length, has_handler, handler_ret, seen_before))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x521B00)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "ret": 0}

    def on_handler(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("handler", ecx, edx))
        return state["ret"]

    machine.hook(HANDLER_STUB, on_handler, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for pkt_id, data_ptr, length, has_handler, handler_ret, seen_before in cases:
        pid = pkt_id & 0xFF
        if pid < MAX_ID:
            machine.w32(TABLE + pid * 4, HANDLER_STUB if has_handler else 0)
            machine.w32(SEEN + pid * 4, seen_before)
        state["events"].clear()
        state["ret"] = handler_ret
        eax = machine.call(
            FUNC,
            length,
            ecx=(0xABCD0000 | pid),
            edx=data_ptr,
            limit=CALL_LIMIT,
        )
        seen_after = machine.r32(SEEN + pid * 4) if pid < MAX_ID else seen_before
        actuals.append((eax & 0xFFFFFFFF, seen_after, tuple(state["events"])))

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
