#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0043b9a0: Disconnect active Battle.net client and clear cached credentials.

    cd tools/emu && .venv/bin/python bnet_client_disconnect.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043b9a0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0043B9A0
G_CLIENT = 0x0077ABF0
G_CTX = 0x007795D4
G_DISCONN_FLAG = 0x00779DA4
STR_DISCONN = 0x006D4E3C
IAT_ODS = 0x006CC200
FN_CLEANUP = 0x00449AD0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_client_guard",
    "wrong_flag_value",
    "skip_clear_361",
    "skip_clear_381",
    "skip_helper_449ad0",
    "skip_vtable_tailcall",
)


def fixed_cases():
    return [
        (False, 0, 0x41, 0x42),
        (True, 0, 0x41, 0x42),
        (True, 7, 0xFF, 0x00),
        (False, 5, 0x77, 0x88),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.choice((False, True)),
            rng.choice((0, 1, 2, 99)),
            rng.randint(1, 255),
            rng.randint(1, 255),
        )
        for _ in range(count)
    ]


def model(has_client, init_flag, b361, b381, defect=None):
    if not has_client and defect != "skip_null_client_guard":
        return (init_flag, b361, b381, ())
    flag = 0 if defect == "wrong_flag_value" else 1
    r361 = b361 if defect == "skip_clear_361" else 0
    r381 = b381 if defect == "skip_clear_381" else 0
    ev = [("ods", STR_DISCONN)]
    if defect != "skip_helper_449ad0":
        ev.append(("cleanup",))
    if defect != "skip_vtable_tailcall":
        ev.append(("vtable_10",))
    return (flag, r361, r381, tuple(ev))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x43B9A0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    client = machine.alloc(0x20)
    ctx = machine.alloc(0x400)
    state = {"events": []}

    vt_stub = emu.STUB + 16 * (len(machine.slots) + 1)
    machine.slots[vt_stub] = ("vtable_10", lambda e: (state["events"].append(("vtable_10",)) or 0, 0))
    machine.w32(client + 0x10, vt_stub)

    def on_ods(e):
        state["events"].append(("ods", e.arg(0)))
        return 0

    def on_cleanup(e):
        state["events"].append(("cleanup",))
        return 0

    machine.slots[machine.r32(IAT_ODS)] = ("OutputDebugStringA", lambda e: (on_ods(e), 1))
    machine.hook(FN_CLEANUP, on_cleanup, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for has_client, init_flag, b361, b381 in cases:
        state["events"] = []
        machine.w32(G_CLIENT, client if has_client else 0)
        machine.w32(G_CTX, ctx)
        machine.w32(G_DISCONN_FLAG, init_flag)
        machine.mu.mem_write(ctx + 0x361, bytes([b361]))
        machine.mu.mem_write(ctx + 0x381, bytes([b381]))
        machine.call(FUNC, limit=CALL_LIMIT)
        act = (
            machine.r32(G_DISCONN_FLAG),
            machine.read(ctx + 0x361, 1)[0],
            machine.read(ctx + 0x381, 1)[0],
            tuple(state["events"]),
        )
        actuals.append(act)
        exp = model(has_client, init_flag, b361, b381)
        assert act == exp, f"mismatch {(has_client, init_flag)}: got {act}, exp {exp}"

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
