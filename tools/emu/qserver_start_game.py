#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052b7a0: QServer game listener setup storing handle in DAT_00882d08.

    cd tools/emu && .venv/bin/python qserver_start_game.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052b7a0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052B7A0
QSERVER_CREATE = 0x006BF760
G_QSERVER = 0x00882D08
CB_PARSE = 0x0052B100
CB_CONNECT = 0x0052B720
CB_DISCONNECT = 0x0052B750
CB_LOCAL = 0x0052B0E0
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_port",
    "wrong_queues",
    "swap_mode_force98",
    "swap_connect_disconnect",
    "skip_global_store",
    "return_zero",
)


def model(mode, force98, handle_ret, defect=None):
    m, f98 = (force98, mode) if defect == "swap_mode_force98" else (mode, force98)
    queues = 2 if defect == "wrong_queues" else 3
    port = 6112 if defect == "wrong_port" else 4000
    c_conn, c_disc = (
        (CB_DISCONNECT, CB_CONNECT) if defect == "swap_connect_disconnect" else (CB_CONNECT, CB_DISCONNECT)
    )
    call = (m & 0xFFFFFFFF, queues, port, f98 & 0xFFFFFFFF, CB_PARSE, c_conn, c_disc, CB_LOCAL)
    stored = 0xCAFEBABE if defect == "skip_global_store" else (handle_ret & 0xFFFFFFFF)
    ret = 0 if defect == "return_zero" else (handle_ret & 0xFFFFFFFF)
    return (ret, stored, (call,))


def fixed_cases():
    return [
        (0, 1, 0x11223344),
        (1, 0, 0x55667788),
        (2, 1, 0x00000000),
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
    ap.add_argument("--seed", type=int, default=0x52B7A0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "handle_ret": 0}

    def on_create(e):
        state["events"].append(tuple(e.arg(i) for i in range(8)))
        return state["handle_ret"]

    machine.hook(QSERVER_CREATE, on_create, 8)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for mode, force98, handle_ret in cases:
        machine.w32(G_QSERVER, 0xCAFEBABE)
        state["events"].clear()
        state["handle_ret"] = handle_ret & 0xFFFFFFFF
        eax = machine.call(FUNC, mode & 0xFFFFFFFF, force98 & 0xFFFFFFFF, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, machine.r32(G_QSERVER), tuple(state["events"])))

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
