#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0040b500: Imagehlp teardown (clear flag, FreeLibrary if loaded, DeleteCriticalSection).

    cd tools/emu && .venv/bin/python imagehlp_teardown.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040b500
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0040B500
G_HMOD = 0x0075CFD8
G_LOADED = 0x0075D014
G_CRITSEC = 0x0075CFBC
IAT_FREE_LIB = 0x006CC14C
IAT_DEL_CS = 0x006CC1FC
CALL_LIMIT = 20000

CLAIMS = (
    "skip_clear_loaded_flag",
    "skip_null_hmod_guard",
    "skip_clear_hmod",
    "skip_delete_critsec",
    "wrong_critsec_addr",
    "return_zero",
)


def model(init_hmod, init_loaded, defect=None):
    new_loaded = init_loaded if defect == "skip_clear_loaded_flag" else 0
    events = []
    if init_hmod != 0 or defect == "skip_null_hmod_guard":
        events.append(("free_lib", init_hmod & 0xFFFFFFFF))
        new_hmod = init_hmod if defect == "skip_clear_hmod" else 0
    else:
        new_hmod = 0
    if defect != "skip_delete_critsec":
        cs = (G_CRITSEC + 4) if defect == "wrong_critsec_addr" else G_CRITSEC
        events.append(("del_cs", cs))
    ret = 0 if defect == "return_zero" else 1
    return (ret, new_loaded, new_hmod, tuple(events))


def fixed_cases():
    return [
        (0, 1),
        (0x10000000, 1),
        (0x76543210, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        hmod = 0 if rng.randrange(3) == 0 else rng.getrandbits(32)
        cases.append((hmod, rng.choice((0, 1, 2))))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x40B500)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    free_stub = machine.alloc(0x10)
    delcs_stub = machine.alloc(0x10)
    machine.w32(IAT_FREE_LIB, free_stub)
    machine.w32(IAT_DEL_CS, delcs_stub)
    state = {"events": []}

    def on_free_lib(e):
        state["events"].append(("free_lib", e.arg(0)))
        return 1

    def on_del_cs(e):
        state["events"].append(("del_cs", e.arg(0)))
        return 0

    machine.hook(free_stub, on_free_lib, 1)
    machine.hook(delcs_stub, on_del_cs, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for init_hmod, init_loaded in cases:
        machine.w32(G_HMOD, init_hmod & 0xFFFFFFFF)
        machine.w32(G_LOADED, init_loaded & 0xFFFFFFFF)
        state["events"].clear()
        eax = machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((
            eax & 0xFFFFFFFF,
            machine.r32(G_LOADED),
            machine.r32(G_HMOD),
            tuple(state["events"]),
        ))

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
