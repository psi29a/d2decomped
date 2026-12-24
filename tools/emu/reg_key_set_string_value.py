#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006b1b20: Write a null-terminated string value to an open registry key.

    cd tools/emu && .venv/bin/python reg_key_set_string_value.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b1b20
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006B1B20
THROW_HRESULT = 0x006B1A30
IAT_LSTRLENA = 0x006CC154
IAT_REGSETVALUEEXA = 0x006CC034
E_FAIL = 0x80004005
CALL_LIMIT = 20000

CLAIMS = (
    "no_null_throw",
    "wrong_throw_hresult",
    "omit_nul_in_cbdata",
    "wrong_hkey_deref",
    "nonzero_reserved_arg",
    "wrong_return_val",
)


def fixed_cases():
    return [
        (0x1111, 0x2222, None, 1, 0, 0),
        (0x1111, 0x2222, 0x3333, 1, 0, 0),
        (0xAAAA, 0xBBBB, 0xCCCC, 1, 12, 0),
        (0x1234, 0x5678, 0x9ABC, 2, 7, 5),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        is_null = rng.random() < 0.25
        hkey = rng.getrandbits(32)
        vname = rng.getrandbits(32)
        vstr = None if is_null else (rng.getrandbits(32) | 1)
        rtype = rng.choice([1, 2, 7])
        slen = rng.randint(0, 200)
        rret = rng.choice([0, 2, 5, 87])
        out.append((hkey, vname, vstr, rtype, slen, rret))
    return out


def model(hkey, vname, vstr, rtype, slen, rret, key_obj_addr, defect=None):
    if vstr is None:
        if defect == "no_null_throw":
            return (0, ())
        hr = 0x80070057 if defect == "wrong_throw_hresult" else E_FAIL
        return (None, (("throw", hr),))
    cb = slen if defect == "omit_nul_in_cbdata" else (slen + 1)
    hk = key_obj_addr if defect == "wrong_hkey_deref" else (hkey & 0xFFFFFFFF)
    resv = 1 if defect == "nonzero_reserved_arg" else 0
    ret = ((rret + 1) & 0xFFFFFFFF) if defect == "wrong_return_val" else (rret & 0xFFFFFFFF)
    return (
        ret,
        (
            ("lstrlenA", vstr & 0xFFFFFFFF),
            ("RegSetValueExA", hk, vname & 0xFFFFFFFF, resv, rtype & 0xFFFFFFFF, vstr & 0xFFFFFFFF, cb & 0xFFFFFFFF),
        ),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6B1B20)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    key_obj = machine.alloc(0x10)
    state = {"events": [], "slen": 0, "rret": 0, "threw": False}

    def on_throw(e):
        state["events"].append(("throw", e.arg(0)))
        state["threw"] = True
        e.mu.emu_stop()
        return 0

    def on_lstrlen(e):
        state["events"].append(("lstrlenA", e.arg(0)))
        return state["slen"]

    def on_regset(e):
        state["events"].append((
            "RegSetValueExA",
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
            e.arg(4),
            e.arg(5),
        ))
        return state["rret"]

    machine.hook(THROW_HRESULT, on_throw, 1)
    machine.slots[machine.r32(IAT_LSTRLENA)] = ("lstrlenA", lambda e: (on_lstrlen(e), 1))
    machine.slots[machine.r32(IAT_REGSETVALUEEXA)] = ("RegSetValueExA", lambda e: (on_regset(e), 6))

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for hkey, vname, vstr, rtype, slen, rret in cases:
        machine.w32(key_obj, hkey)
        state["events"].clear()
        state["slen"] = slen
        state["rret"] = rret
        state["threw"] = False
        ret = machine.call(FUNC, vname, 0 if vstr is None else vstr, rtype, ecx=key_obj, limit=CALL_LIMIT)
        actuals.append((None if state["threw"] else ret, tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, key_obj)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, key_obj, defect=defect)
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
