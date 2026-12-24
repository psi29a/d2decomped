#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0040fd40: SEH-wrapped destructor for the log manager message list calling FUN_0040faa0.

    cd tools/emu && .venv/bin/python log_msg_list_dtor.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040fd40
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0040FD40
FN_CLEAR = 0x0040FAA0
SEH_HANDLER = 0x006C9D08
CALL_LIMIT = 20000

CLAIMS = (
    "skip_clear_call",
    "wrong_this_arg",
    "wrong_seh_handler",
    "wrong_seh_state",
    "skip_seh_restore",
    "clobber_ret_value",
)


def model(this_ptr, clear_ret, init_seh, defect=None):
    called = defect != "skip_clear_call"
    arg_ecx = (this_ptr ^ 1) if defect == "wrong_this_arg" else (this_ptr & 0xFFFFFFFF)
    handler = (SEH_HANDLER + 4) if defect == "wrong_seh_handler" else SEH_HANDLER
    state = 0 if defect == "wrong_seh_state" else 0xFFFFFFFF
    final_seh = (init_seh ^ 0x10) if defect == "skip_seh_restore" else (init_seh & 0xFFFFFFFF)
    ret = 0 if defect == "clobber_ret_value" else (clear_ret & 0xFFFFFFFF)
    call_rec = (arg_ecx, handler, state) if called else None
    return (call_rec, final_seh, ret)


def fixed_cases():
    return [
        (0x00100000, 0x00000000, 0xFFFFFFFF),
        (0x00200004, 0x00000001, 0x0019FF00),
        (0x12345678, 0xDEADBEEF, 0x0019FF40),
        (0x00000000, 0x80000000, 0x0019FF80),
        (0xCAFEBABE, 0x7FFFFFFF, 0x0019FFC0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x40FD40)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    fs_base = machine.mu.reg_read(emu.UC_X86_REG_FS_BASE)
    state = {"clear_ret": 0, "call_rec": None}

    def h_clear(e):
        ecx = e.mu.reg_read(emu.UC_X86_REG_ECX) & 0xFFFFFFFF
        seh_node = e.r32(fs_base)
        handler = e.r32(seh_node + 4)
        trylevel = e.r32(seh_node + 8)
        state["call_rec"] = (ecx, handler, trylevel)
        return state["clear_ret"]

    machine.hook(FN_CLEAR, h_clear, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for this_ptr, clear_ret, init_seh in cases:
        state["clear_ret"] = clear_ret & 0xFFFFFFFF
        state["call_rec"] = None
        machine.w32(fs_base, init_seh & 0xFFFFFFFF)
        eax = machine.call(FUNC, ecx=this_ptr, limit=CALL_LIMIT)
        final_seh = machine.r32(fs_base)
        actuals.append((state["call_rec"], final_seh, eax & 0xFFFFFFFF))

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
