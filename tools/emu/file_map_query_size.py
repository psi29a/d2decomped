#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00516c40: Query required buffer size via FUN_00516ac0 on ERROR_INSUFFICIENT_BUFFER.

    cd tools/emu && .venv/bin/python file_map_query_size.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00516c40
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00516C40
HELPER = 0x00516AC0
ERR_INSUFFICIENT_BUFFER = 0x7A
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_error_code",
    "skip_clear_last_error",
    "return_size_on_success",
    "always_return_zero",
    "pass_nonzero_stack_arg",
    "skip_zero_init_local",
)


def model(ecx_in, helper_ret, last_err_in, write_out, out_size, defect=None):
    stack_arg = 1 if defect == "pass_nonzero_stack_arg" else 0
    events = [("helper", ecx_in, stack_arg)]
    local_val = out_size if write_out else (0xDEADBEEF if defect == "skip_zero_init_local" else 0)
    if helper_ret != 0:
        ret = local_val if defect == "return_size_on_success" else 0
        return (ret, last_err_in, tuple(events))
    want_err = 0x7B if defect == "wrong_error_code" else ERR_INSUFFICIENT_BUFFER
    if last_err_in == want_err:
        final_err = last_err_in if defect == "skip_clear_last_error" else 0
        ret = 0 if defect == "always_return_zero" else local_val
        return (ret, final_err, tuple(events))
    return (0, last_err_in, tuple(events))


def fixed_cases():
    return [
        (0x1111, 0, ERR_INSUFFICIENT_BUFFER, True, 0x240),
        (0x2222, 0, ERR_INSUFFICIENT_BUFFER, False, 0),
        (0x3333, 0, 0x7B, True, 0x100),
        (0x4444, 0, 0, True, 0x100),
        (0x5555, 1, ERR_INSUFFICIENT_BUFFER, True, 0x300),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.choice((0, 0, 1, 2)),
            rng.choice((0, ERR_INSUFFICIENT_BUFFER, ERR_INSUFFICIENT_BUFFER, 0x7B, 5)),
            rng.choice((True, True, False)),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x516C40)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "ret": 0, "err": 0, "write_out": False, "out_size": 0}

    def on_helper(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("helper", ecx, e.arg(0)))
        if state["write_out"]:
            e.w32(edx, state["out_size"])
        e.last_error = state["err"]
        return state["ret"]

    machine.hook(HELPER, on_helper, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for c in cases:
        ecx_in, helper_ret, last_err_in, write_out, out_size = c
        state["events"].clear()
        state["ret"] = helper_ret
        state["err"] = last_err_in
        state["write_out"] = write_out
        state["out_size"] = out_size
        machine.last_error = 0x55
        eax = machine.call(FUNC, ecx=ecx_in, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, machine.last_error, tuple(state["events"])))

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
