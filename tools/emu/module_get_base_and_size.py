#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00402a90: Query module base address and image size via GetModuleInformation.

    cd tools/emu && .venv/bin/python module_get_base_and_size.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00402a90
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00402A90
G_HMODULE = 0x0098A680
IAT_GET_CUR_PROC = 0x006CC13C
FN_GET_MOD_INFO = 0x006B13C8
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_struct_size",
    "skip_null_hmod_guard",
    "invert_api_success",
    "swap_out_fields",
    "return_zero_on_success",
    "write_outputs_on_failure",
)


def fixed_cases():
    return [
        (0, 0x1111, 1, 0x00400000, 0x00300000),
        (0x00400000, 0xFFFF, 1, 0x00400000, 0x00280000),
        (0x10000000, 0x2222, 0, 0x10000000, 0x00050000),
        (0x70000000, 0x3333, 1, 0x70000000, 0x00010000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.choice((0, rng.getrandbits(32) | 0x10000)),
            rng.getrandbits(32),
            rng.choice((0, 1)),
            rng.getrandbits(32),
            rng.getrandbits(32),
        )
        for _ in range(count)
    ]


def model(hmod, hproc, api_ok, base_val, size_val, defect=None):
    init_base = 0xDEADBEEF
    init_size = 0xCAFEBABE
    if hmod == 0 and defect != "skip_null_hmod_guard":
        return (0, init_base, init_size, ())
    cb = 0x10 if defect == "wrong_struct_size" else 0x0C
    ev = (("GetCurrentProcess",), ("GetModuleInformation", hproc, hmod, cb))
    ok = (api_ok == 0) if defect == "invert_api_success" else (api_ok != 0)
    if not ok:
        if defect == "write_outputs_on_failure":
            return (0, base_val, size_val, ev)
        return (0, init_base, init_size, ev)
    if defect == "swap_out_fields":
        ob, osz = size_val, base_val
    else:
        ob, osz = base_val, size_val
    ret = 0 if defect == "return_zero_on_success" else 1
    return (ret, ob, osz, ev)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x402A90)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "hproc": 0, "ok": 0, "base": 0, "size": 0}

    def on_get_cur_proc(e):
        state["events"].append(("GetCurrentProcess",))
        return state["hproc"]

    def on_get_mod_info(e):
        hp = e.arg(0)
        hm = e.arg(1)
        mi = e.arg(2)
        cb = e.arg(3)
        state["events"].append(("GetModuleInformation", hp, hm, cb))
        if state["ok"]:
            e.w32(mi, state["base"])
            e.w32(mi + 4, state["size"])
            e.w32(mi + 8, 0)
            return 1
        return 0

    cur_proc_stub = machine.r32(IAT_GET_CUR_PROC)
    machine.slots[cur_proc_stub] = ("GetCurrentProcess", lambda e: (on_get_cur_proc(e), 0))
    machine.hook(FN_GET_MOD_INFO, on_get_mod_info, 4)

    out_base = machine.alloc(4)
    out_size = machine.alloc(4)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for hmod, hproc, api_ok, base_val, size_val in cases:
        state["events"] = []
        state["hproc"] = hproc
        state["ok"] = api_ok
        state["base"] = base_val
        state["size"] = size_val
        machine.w32(G_HMODULE, hmod)
        machine.w32(out_base, 0xDEADBEEF)
        machine.w32(out_size, 0xCAFEBABE)
        ret = machine.call(FUNC, out_base, out_size, limit=CALL_LIMIT) & 0xFF
        act = (ret, machine.r32(out_base), machine.r32(out_size), tuple(state["events"]))
        actuals.append(act)
        exp = model(hmod, hproc, api_ok, base_val, size_val)
        assert act == exp, f"mismatch {(hmod, hproc, api_ok)}: got {act}, exp {exp}"

    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*c, defect=claim) != act
                for c, act in zip(cases, actuals)
            )
            assert caught, f"mutation not caught: {claim}"
        print(f"OK {len(cases)} cases, {len(CLAIMS)}/{len(CLAIMS)} mutations caught")
    else:
        print(f"OK {len(cases)} cases")


if __name__ == "__main__":
    main()
