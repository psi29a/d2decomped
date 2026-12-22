#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0061c100: Query day phase (+4) and optional integer progress (+8 / +0x28).

    cd tools/emu && .venv/bin/python env_day_phase_get.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0061c100
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0061C100
ENV_LOOKUP = 0x0061AA60
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_lookup_ecx",
    "skip_null_zero_out",
    "wrong_null_return",
    "skip_div_zero_guard",
    "wrong_div_formula",
    "wrong_phase_return",
)


def c_idiv(a, b):
    q = int(a / b)
    return q & 0xFFFFFFFF


def model(arg, has_env, has_out, phase, num, den, init_out, defect=None):
    lk = 0 if defect == "wrong_lookup_ecx" else (arg & 0xFFFFFFFF)
    if not has_env:
        out_val = init_out
        if has_out and defect != "skip_null_zero_out":
            out_val = 0
        ret = 1 if defect == "wrong_null_return" else 0
        return (lk, ret, out_val)
    out_val = init_out
    if has_out:
        if den == 0:
            out_val = init_out if defect == "skip_div_zero_guard" else 0
        else:
            if defect == "wrong_div_formula":
                out_val = (num + den) & 0xFFFFFFFF
            else:
                out_val = c_idiv(num, den)
    ret = (phase ^ 1) & 0xFFFFFFFF if defect == "wrong_phase_return" else (phase & 0xFFFFFFFF)
    return (lk, ret, out_val)


def fixed_cases():
    return [
        (0x10, False, False, 0, 0, 0, 0x999),
        (0x20, False, True, 0, 0, 0, 0x999),
        (0x30, True, False, 2, 100, 10, 0x999),
        (0x40, True, True, 1, 100, 0, 0x999),
        (0x50, True, True, 3, -75, 10, 0x999),
        (0x60, True, True, 0, 420, 20, 0x999),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        arg = rng.getrandbits(32)
        has_env = rng.choice([True, True, False])
        has_out = rng.choice([True, True, False])
        phase = rng.randint(0, 3)
        num = rng.randint(-100000, 100000)
        den = rng.choice([0, 1, 5, -7, rng.randint(1, 500)])
        init_out = rng.getrandbits(32)
        cases.append((arg, has_env, has_out, phase, num, den, init_out))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x61C100)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    env = machine.alloc(0x40)
    out_buf = machine.alloc(0x10)
    state = {"lk": 0, "has_env": False}

    def on_lookup(e):
        state["lk"] = e.mu.reg_read(UC_X86_REG_ECX)
        return env if state["has_env"] else 0

    machine.hook(ENV_LOOKUP, on_lookup, 0)

    cases = gen_cases(args.count, args.seed)
    observed = []
    for arg, has_env, has_out, phase, num, den, init_out in cases:
        state["has_env"] = has_env
        machine.w32(env + 0x04, phase)
        machine.w32(env + 0x08, num & 0xFFFFFFFF)
        machine.w32(env + 0x28, den & 0xFFFFFFFF)
        machine.w32(out_buf, init_out)

        ret = machine.call(FUNC, arg, out_buf if has_out else 0, limit=CALL_LIMIT)
        got = (state["lk"], ret, machine.r32(out_buf))
        want = model(arg, has_env, has_out, phase, num, den, init_out)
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
