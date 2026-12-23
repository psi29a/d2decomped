#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0043f5f0: Write Battle.net profile sex/location/description via interface slot +0x74.

    cd tools/emu && .venv/bin/python bnet_profile_fields_write.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043f5f0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0043F5F0
DAT_IFACE = 0x0077B09C
KEYS_PTR = 0x0070CD54
STUB_WRITE = 0x00401000
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_count_edx",
    "wrong_keys_ptr",
    "swap_sex_location",
    "swap_location_desc",
    "wrong_account_ecx",
    "return_zero",
)


def model(account, sex, loc, desc, cb_ret, defect=None):
    acc = 0 if defect == "wrong_account_ecx" else (account & 0xFFFFFFFF)
    cnt = 2 if defect == "wrong_count_edx" else 3
    keys = 0 if defect == "wrong_keys_ptr" else KEYS_PTR
    v0, v1, v2 = sex & 0xFFFFFFFF, loc & 0xFFFFFFFF, desc & 0xFFFFFFFF
    if defect == "swap_sex_location":
        v0, v1 = v1, v0
    elif defect == "swap_location_desc":
        v1, v2 = v2, v1
    ret = 0 if defect == "return_zero" else (cb_ret & 0xFFFFFFFF)
    return (ret, (("write", acc, cnt, keys, (v0, v1, v2)),))


def fixed_cases():
    return [
        (0x1001, 0x2002, 0x3003, 0x4004, 1),
        (0xAAAA, 0xBBBB, 0xCCCC, 0xDDDD, 0),
        (0x12345678, 0x11, 0x22, 0x33, 0x99),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x43F5F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    iface = machine.alloc(0xA0)
    machine.w32(DAT_IFACE, iface)
    machine.w32(iface + 0x74, STUB_WRITE)
    state = {"events": [], "cb_ret": 0}

    def on_write(e):
        vals_ptr = e.arg(1)
        vals = (e.r32(vals_ptr), e.r32(vals_ptr + 4), e.r32(vals_ptr + 8))
        state["events"].append((
            "write",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            vals,
        ))
        return state["cb_ret"]

    machine.hook(STUB_WRITE, on_write, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for account, sex, loc, desc, cb_ret in cases:
        state["events"].clear()
        state["cb_ret"] = cb_ret
        ret = machine.call(
            FUNC,
            loc,
            desc,
            ecx=account,
            edx=sex,
            limit=CALL_LIMIT,
        ) & 0xFFFFFFFF
        actuals.append((ret, tuple(state["events"])))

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
