#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045ff70: Reset session globals, call FUN_0044da70, set arg+0x18/+0x1c, call FUN_00420290.

    cd tools/emu && .venv/bin/python client_session_reset_and_notify.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045ff70
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0045FF70
G_FLAG1 = 0x007A5254
G_FLAG0 = 0x007A5248
FN_RESET = 0x0044DA70
FN_NOTIFY = 0x00420290
CALL_LIMIT = 5000

CLAIMS = (
    "zero_7a5254_not_1",
    "nonzero_7a5248",
    "skip_44da70",
    "swap_arg_fields",
    "wrong_notify_arg",
    "zero_return_value",
)


def model(init_g1, init_g0, init_a18, init_a1c, notify_ret, defect=None):
    del init_g1, init_g0, init_a18, init_a1c
    g1 = 0 if defect == "zero_7a5254_not_1" else 1
    g0 = 1 if defect == "nonzero_7a5248" else 0
    a18, a1c = (0, 1) if defect == "swap_arg_fields" else (1, 0)
    events = []
    if defect != "skip_44da70":
        events.append(("reset", g1, g0))
    arg_ok = defect != "wrong_notify_arg"
    events.append(("notify", arg_ok, a18, a1c))
    ret = 0 if defect == "zero_return_value" else (notify_ret & 0xFFFFFFFF)
    return (ret, (g1, g0), (a18, a1c), tuple(events))


def fixed_cases():
    return [
        (0, 1, 0, 1, 0x1234),
        (9, 9, 9, 9, 1),
        (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        out.append(tuple(rng.getrandbits(32) for _ in range(5)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x45FF70)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    arg_buf = machine.alloc(0x40)
    state = {"events": [], "ret": 0}

    def on_reset(e):
        state["events"].append(("reset", e.r32(G_FLAG1), e.r32(G_FLAG0)))
        return 0

    def on_notify(e):
        p = e.arg(0)
        state["events"].append(("notify", p == arg_buf, e.r32(arg_buf + 0x18), e.r32(arg_buf + 0x1C)))
        return state["ret"]

    machine.hook(FN_RESET, on_reset, 0)
    machine.hook(FN_NOTIFY, on_notify, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for ig1, ig0, ia18, ia1c, nret in cases:
        state["events"].clear()
        state["ret"] = nret
        machine.w32(G_FLAG1, ig1)
        machine.w32(G_FLAG0, ig0)
        machine.w32(arg_buf + 0x18, ia18)
        machine.w32(arg_buf + 0x1C, ia1c)
        eax = machine.call(FUNC, arg_buf, limit=CALL_LIMIT)
        actuals.append((
            eax & 0xFFFFFFFF,
            (machine.r32(G_FLAG1), machine.r32(G_FLAG0)),
            (machine.r32(arg_buf + 0x18), machine.r32(arg_buf + 0x1C)),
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
