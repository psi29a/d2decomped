#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00463bc0: Place client unit in room (+0xc4 |= 0x22, static_path_init, unit_stamp_footprint, unit_link_in).

    cd tools/emu && .venv/bin/python client_unit_place_in_room.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00463bc0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00463BC0
STATIC_PATH_INIT = 0x00620AE0
UNIT_STAMP_FOOTPRINT = 0x00620A70
UNIT_LINK_IN = 0x0064C350
CALL_LIMIT = 20000

CLAIMS = (
    "skip_flag_or",
    "wrong_flag_mask",
    "swap_xy_args",
    "swap_init_and_stamp_order",
    "skip_unit_link_in",
    "ignore_return",
)


def model(has_unit, init_flags, room, x, y, link_ret, unit_addr, defect=None):
    u = unit_addr if has_unit else 0
    if has_unit:
        if defect == "skip_flag_or":
            out_flags = init_flags & 0xFFFFFFFF
        elif defect == "wrong_flag_mask":
            out_flags = (init_flags | 0x20) & 0xFFFFFFFF
        else:
            out_flags = (init_flags | 0x22) & 0xFFFFFFFF
    else:
        out_flags = init_flags & 0xFFFFFFFF

    ax, ay = (y & 0xFFFFFFFF, x & 0xFFFFFFFF) if defect == "swap_xy_args" else (x & 0xFFFFFFFF, y & 0xFFFFFFFF)
    c1 = ("init", u, room & 0xFFFFFFFF, ax, ay)
    c2 = ("stamp", u, room & 0xFFFFFFFF, ax, ay)
    events = [c2, c1] if defect == "swap_init_and_stamp_order" else [c1, c2]
    if defect != "skip_unit_link_in":
        events.append(("link", u, room & 0xFFFFFFFF))
    ret = 0 if defect == "ignore_return" else (link_ret & 0xFFFFFFFF)
    return (ret, out_flags, tuple(events))


def fixed_cases():
    return [
        (False, 0x00000000, 0x1000, 10, 20, 0x1111),
        (True, 0x00000000, 0x2000, 30, 40, 0x2222),
        (True, 0x80000001, 0x3000, 0x123, 0x456, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((False, True, True, True)),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x463BC0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    unit = machine.alloc(0x100)
    state = {"events": [], "ret": 0}

    def h_init(e):
        state["events"].append(("init", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def h_stamp(e):
        state["events"].append(("stamp", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def h_link(e):
        state["events"].append(("link", e.arg(0), e.arg(1)))
        return state["ret"]

    machine.hook(STATIC_PATH_INIT, h_init, 4)
    machine.hook(UNIT_STAMP_FOOTPRINT, h_stamp, 4)
    machine.hook(UNIT_LINK_IN, h_link, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_unit, init_flags, room, x, y, link_ret in cases:
        machine.w32(unit + 0xC4, init_flags)
        state["events"].clear()
        state["ret"] = link_ret
        eax = machine.call(
            FUNC,
            x,
            regs={"esi": unit if has_unit else 0, "edi": room, "ebx": y},
            limit=CALL_LIMIT,
        )
        actuals.append((eax & 0xFFFFFFFF, machine.r32(unit + 0xC4), tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, unit)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, unit, defect=defect)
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
