#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00521b50: Battle.net SRP context initializer (loads g, N and seeds RNG).

    cd tools/emu && .venv/bin/python srp_context_init.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00521b50
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00521B50
SRP_CTX = 0x0088273C
G_PTR = 0x00730164
G_LEN_ADDR = 0x00730168
N_PTR = 0x0073016C
N_LEN_ADDR = 0x0073018C
IAT_TICK = 0x006CC260
SET_PARAMS = 0x005285A0
SEED_RNG = 0x00528620
CALL_LIMIT = 20000

CLAIMS = (
    "swap_g_n_lengths",
    "wrong_g_ptr",
    "wrong_n_ptr",
    "wrong_ctx_ptr",
    "skip_seed_call",
    "wrong_seed_value",
)


def model(g_len, n_len, tick_ret, defect=None):
    ctx = (SRP_CTX + 4) if defect == "wrong_ctx_ptr" else SRP_CTX
    gl, nl = (n_len, g_len) if defect == "swap_g_n_lengths" else (g_len, n_len)
    gp = (G_PTR + 4) if defect == "wrong_g_ptr" else G_PTR
    np = (N_PTR + 4) if defect == "wrong_n_ptr" else N_PTR
    events = [
        ("set_params", ctx, gl & 0xFFFFFFFF, gp, nl & 0xFFFFFFFF, np),
        ("tick",),
    ]
    if defect != "skip_seed_call":
        sv = ((tick_ret + 1) & 0xFFFFFFFF) if defect == "wrong_seed_value" else (tick_ret & 0xFFFFFFFF)
        events.append(("seed", ctx, sv))
    return tuple(events)


def fixed_cases():
    return [
        (1, 0x20, 0x12345678),
        (4, 0x40, 0x00000000),
        (2, 0x10, 0xFFFFFFFF),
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
    ap.add_argument("--seed", type=int, default=0x521B50)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    tick_stub = machine.alloc(0x10)
    machine.w32(IAT_TICK, tick_stub)
    state = {"events": [], "tick_ret": 0}

    def on_set_params(e):
        state["events"].append((
            "set_params",
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
        ))
        return 0

    def on_tick(_e):
        state["events"].append(("tick",))
        return state["tick_ret"]

    def on_seed(e):
        state["events"].append((
            "seed",
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            e.arg(0),
        ))
        return 0

    machine.hook(SET_PARAMS, on_set_params, 4)
    machine.hook(tick_stub, on_tick, 0)
    machine.hook(SEED_RNG, on_seed, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for g_len, n_len, tick_ret in cases:
        machine.w32(G_LEN_ADDR, g_len & 0xFFFFFFFF)
        machine.w32(N_LEN_ADDR, n_len & 0xFFFFFFFF)
        state["events"].clear()
        state["tick_ret"] = tick_ret & 0xFFFFFFFF
        machine.call(FUNC, limit=CALL_LIMIT)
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
