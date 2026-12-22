#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00460190: Client frame scene drawing pipeline with begin/end frame guards.

    cd tools/emu && .venv/bin/python client_frame_draw_scene.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00460190
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00460190
G_ARG0 = 0x007A524C
G_ARG1 = 0x007A5250
CALL_LIMIT = 20000

CLAIMS = (
    "invert_4f6070_guard",
    "invert_4f60f0_guard",
    "swap_460060_args",
    "skip_4684c0",
    "skip_tail_4f6190",
    "wrong_4f60f0_first_arg",
)


def fixed_cases():
    return [
        (1, 1, 10, 20),
        (0, 0, 10, 20),
        (0, 1, 10, 20),
        (0, 1, 0x1111, 0x2222),
        (2, 0, 0, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (rng.choice((0, 0, 1)), rng.choice((0, 1, 1)), rng.getrandbits(32), rng.getrandbits(32))
        for _ in range(count)
    ]


def model(r_6070, r_60f0, g0, g1, defect=None):
    events = [("4f6070",)]
    if (r_6070 == 0) if defect == "invert_4f6070_guard" else (r_6070 != 0):
        return tuple(events)
    first = 0 if defect == "wrong_4f60f0_first_arg" else 1
    events.append(("4f60f0", first, 0, 0, 0))
    if (r_60f0 != 0) if defect == "invert_4f60f0_guard" else (r_60f0 == 0):
        return tuple(events)
    events.extend((
        ("4f63b0", 0),
        ("4fb0d0",),
        ("45fbc0", 0),
        ("45ffc0",),
        ("460060", g1, g0) if defect == "swap_460060_args" else ("460060", g0, g1),
        ("4600f0",),
    ))
    if defect != "skip_4684c0":
        events.append(("4684c0",))
    if defect != "skip_tail_4f6190":
        events.append(("4f6190",))
    return tuple(events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x460190)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    events = []
    st = {"r0": 0, "r1": 0}

    machine.hook(0x004F6070, lambda e: events.append(("4f6070",)) or st["r0"], 0)
    machine.hook(0x004F60F0, lambda e: events.append(("4f60f0", e.arg(0), e.arg(1), e.arg(2), e.arg(3))) or st["r1"], 4)
    machine.hook(0x004F63B0, lambda e: events.append(("4f63b0", e.arg(0))) or 0, 1)
    machine.hook(0x004FB0D0, lambda e: events.append(("4fb0d0",)) or 0, 0)
    machine.hook(0x0045FBC0, lambda e: events.append(("45fbc0", e.arg(0))) or 0, 1)
    machine.hook(0x0045FFC0, lambda e: events.append(("45ffc0",)) or 0, 0)
    machine.hook(0x00460060, lambda e: events.append(("460060", e.arg(0), e.arg(1))) or 0, 2)
    machine.hook(0x004600F0, lambda e: events.append(("4600f0",)) or 0, 0)
    machine.hook(0x004684C0, lambda e: events.append(("4684c0",)) or 0, 0)
    machine.hook(0x004F6190, lambda e: events.append(("4f6190",)) or 0, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for r_6070, r_60f0, g0, g1 in cases:
        events.clear()
        st["r0"] = r_6070
        st["r1"] = r_60f0
        machine.w32(G_ARG0, g0)
        machine.w32(G_ARG1, g1)
        machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append(tuple(events))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    print(f"OK: {len(cases)} cases")
    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
