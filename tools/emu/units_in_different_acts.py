#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00548ac0: Return 1 when two units are in different acts, else 0.

    cd tools/emu && .venv/bin/python units_in_different_acts.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00548ac0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00548AC0
UNIT_ROOM = 0x00620BB0
ROOM_LEVEL_ID = 0x0061A1B0
LEVEL_ACT_INDEX = 0x006427F0
CALL_LIMIT = 20000

CLAIMS = (
    "invert_result",
    "return_two_on_diff",
    "compare_full_32bit_act",
    "skip_second_unit_lookup",
    "always_zero",
    "always_one",
)


def fixed_cases():
    return [
        (0x1001, 0x2002, 0x10, 0x20, 1, 2, 0x00000000, 0x00000000),
        (0x1001, 0x2002, 0x10, 0x20, 1, 40, 0x00000000, 0x00000001),
        (0x1001, 0x2002, 0x10, 0x20, 1, 40, 0x12345602, 0xABCDEF02),
        (0x1001, 0x2002, 0x10, 0x20, 75, 109, 0x00000003, 0x00000004),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        u1 = rng.getrandbits(32)
        u2 = rng.getrandbits(32)
        r1 = rng.getrandbits(32)
        r2 = rng.getrandbits(32)
        l1 = rng.randint(1, 136)
        l2 = rng.randint(1, 136)
        a1 = (rng.getrandbits(24) << 8) | rng.randint(0, 4)
        a2 = (rng.getrandbits(24) << 8) | rng.randint(0, 4)
        out.append((u1, u2, r1, r2, l1, l2, a1, a2))
    return out


def model(u1, u2, r1, r2, l1, l2, a1, a2, defect=None):
    events = [
        ("unit_room", u1 & 0xFFFFFFFF),
        ("room_level", r1 & 0xFFFFFFFF),
        ("level_act", l1 & 0xFFFFFFFF),
    ]
    if defect != "skip_second_unit_lookup":
        events.extend([
            ("unit_room", u2 & 0xFFFFFFFF),
            ("room_level", r2 & 0xFFFFFFFF),
            ("level_act", l2 & 0xFFFFFFFF),
        ])
    if defect == "compare_full_32bit_act":
        diff = (a1 & 0xFFFFFFFF) != (a2 & 0xFFFFFFFF)
    else:
        diff = (a1 & 0xFF) != (a2 & 0xFF)
    if defect == "invert_result":
        ret = 0 if diff else 1
    elif defect == "return_two_on_diff":
        ret = 2 if diff else 0
    elif defect == "always_zero":
        ret = 0
    elif defect == "always_one":
        ret = 1
    else:
        ret = 1 if diff else 0
    return (ret, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x548AC0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "rooms": [], "levels": [], "acts": []}

    def on_room(e):
        state["events"].append(("unit_room", e.arg(0)))
        return state["rooms"].pop(0)

    def on_level(e):
        state["events"].append(("room_level", e.arg(0)))
        return state["levels"].pop(0)

    def on_act(e):
        state["events"].append(("level_act", e.arg(0)))
        return state["acts"].pop(0)

    machine.hook(UNIT_ROOM, on_room, 1)
    machine.hook(ROOM_LEVEL_ID, on_level, 1)
    machine.hook(LEVEL_ACT_INDEX, on_act, 1)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for u1, u2, r1, r2, l1, l2, a1, a2 in cases:
        state["events"].clear()
        state["rooms"] = [r1, r2]
        state["levels"] = [l1, l2]
        state["acts"] = [a1, a2]
        ret = machine.call(FUNC, ecx=u1, edx=u2, limit=CALL_LIMIT)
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
