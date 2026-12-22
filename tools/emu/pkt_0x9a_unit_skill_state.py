#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045dec0: S->C packet 0x9a handler (unit lookup and FUN_004ca230 dispatch).

    cd tools/emu && .venv/bin/python pkt_0x9a_unit_skill_state.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045dec0
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0045DEC0
CLIENT_UNIT_FIND = 0x00463990
DISPATCH = 0x004CA230
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_unit_guard",
    "sign_extend_unit_type",
    "sign_extend_edx_word",
    "swap_stack_words",
    "sign_extend_byte_a",
    "skip_dispatch",
)


def s8_u32(v):
    return (v - 0x100) & 0xFFFFFFFF if (v & 0x80) else v


def s16_u32(v):
    return (v - 0x10000) & 0xFFFFFFFF if (v & 0x8000) else v


def model(utype, uid, w6, ba, wb, wd, wf, unit_ptr, defect=None):
    ut = s8_u32(utype) if defect == "sign_extend_unit_type" else (utype & 0xFF)
    events = [("find", uid & 0xFFFFFFFF, ut)]
    if unit_ptr == 0 and defect != "skip_null_unit_guard":
        return tuple(events)
    if defect == "skip_dispatch":
        return tuple(events)
    dx = s16_u32(w6) if defect == "sign_extend_edx_word" else (w6 & 0xFFFF)
    a0 = s8_u32(ba) if defect == "sign_extend_byte_a" else (ba & 0xFF)
    if defect == "swap_stack_words":
        a1, a2, a3 = (wd & 0xFFFF, wb & 0xFFFF, wf & 0xFFFF)
    else:
        a1, a2, a3 = (wb & 0xFFFF, wd & 0xFFFF, wf & 0xFFFF)
    events.append(("dispatch", unit_ptr, dx, a0, a1, a2, a3))
    return tuple(events)


def fixed_cases():
    return [
        (0x01, 0x11223344, 0x1234, 0x05, 0x1000, 0x2000, 0x3000, 0),
        (0x81, 0x55667788, 0x8001, 0x80, 0x0011, 0x0022, 0x0033, 0x1000),
        (0x00, 0x00000001, 0x0000, 0x00, 0xFFFF, 0x0001, 0x8000, 0x2000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.randrange(256),
            rng.getrandbits(32),
            rng.getrandbits(16),
            rng.randrange(256),
            rng.getrandbits(16),
            rng.getrandbits(16),
            rng.getrandbits(16),
            0 if rng.randrange(4) == 0 else (0x1000 + rng.randrange(16) * 0x10),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x45DEC0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pkt = machine.alloc(0x20)
    state = {"events": [], "unit_ptr": 0}

    def on_find(e):
        state["events"].append((
            "find",
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
        ))
        return state["unit_ptr"]

    def on_dispatch(e):
        state["events"].append((
            "dispatch",
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
        ))
        return 0

    machine.hook(CLIENT_UNIT_FIND, on_find, 0)
    machine.hook(DISPATCH, on_dispatch, 4)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for utype, uid, w6, ba, wb, wd, wf, unit_ptr in cases:
        buf = struct.pack("<BBIHHBHHH", 0x9A, utype, uid, w6, 0, ba, wb, wd, wf)
        machine.mu.mem_write(pkt, buf)
        state["events"].clear()
        state["unit_ptr"] = unit_ptr
        machine.call(FUNC, ecx=pkt, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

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
