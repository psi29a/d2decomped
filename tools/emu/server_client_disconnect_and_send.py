#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052c570: Disconnect client from game if present, then forward packet send.

    cd tools/emu && .venv/bin/python server_client_disconnect_and_send.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052c570
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052C570
GAME_HAS_CLIENT = 0x005381C0
GAME_DROP_CLIENT = 0x00539DA0
NET_SEND = 0x0052B4F0
CALL_LIMIT = 5000

CLAIMS = (
    "skip_null_game_check",
    "invert_lookup_check",
    "wrong_disconnect_flag",
    "skip_send_when_disconnected",
    "swap_send_args",
    "zero_return_value",
)


def model(game, client_id, arg1, arg2, has_client, send_ret, defect=None):
    events = []
    disconnected = False
    if game != 0 or defect == "skip_null_game_check":
        events.append(("has", game, client_id))
        cond = (has_client == 0) if defect == "invert_lookup_check" else (has_client != 0)
        if cond:
            flag = 0 if defect == "wrong_disconnect_flag" else 1
            events.append(("drop", game, client_id, flag))
            disconnected = True
    if not (defect == "skip_send_when_disconnected" and disconnected):
        a1, a2 = (arg2, arg1) if defect == "swap_send_args" else (arg1, arg2)
        events.append(("send", client_id, a1, a2))
    ret = 0 if defect == "zero_return_value" else (send_ret & 0xFFFFFFFF)
    return (ret, tuple(events))


def fixed_cases():
    return [
        (0, 0x11, 0x2000, 0x40, 1, 0xAA),
        (0x5000, 0x22, 0x2004, 0x44, 0, 0xBB),
        (0x5000, 0x33, 0x2008, 0x48, 1, 0xCC),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        out.append((
            0 if rng.choice((True, False, False)) else rng.getrandbits(32) | 1,
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice((0, 1, 2)),
            rng.getrandbits(32),
        ))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52C570)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "has_client": 0, "send_ret": 0}

    def on_has(e):
        state["events"].append((
            "has",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
        ))
        return state["has_client"]

    def on_drop(e):
        state["events"].append((
            "drop",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
        ))
        return 0

    def on_send(e):
        state["events"].append(("send", e.arg(0), e.arg(1), e.arg(2)))
        return state["send_ret"]

    machine.hook(GAME_HAS_CLIENT, on_has, 0)
    machine.hook(GAME_DROP_CLIENT, on_drop, 1)
    machine.hook(NET_SEND, on_send, 3)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for game, client_id, arg1, arg2, has_client, send_ret in cases:
        state["events"].clear()
        state["has_client"] = has_client
        state["send_ret"] = send_ret
        eax = machine.call(FUNC, arg1, arg2, ecx=game, edx=client_id, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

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
