#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044e0b0: Game window activate/deactivate handler branching on DAT_007a0620.

    cd tools/emu && .venv/bin/python game_window_activate_handler.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044e0b0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0044E0B0
FN_A = 0x00453DE0
FN_B = 0x00467A00
FN_C = 0x00477EE0
G_COND = 0x007A0620
G_CLR = 0x007A065C
G_SET = 0x007A0674
CALL_LIMIT = 20000

CLAIMS = (
    "invert_branch",
    "skip_clear_7a065c",
    "skip_fn_b",
    "skip_set_7a0674",
    "clear_1c_on_nonzero",
    "wrong_msg_18_nonzero",
)


def model(cond, init_65c, init_674, init_18, init_1c, defect=None):
    g65c = init_65c if defect == "skip_clear_7a065c" else 0
    taken = (cond == 0) if defect == "invert_branch" else (cond != 0)
    if taken:
        events = [("a",)]
        if defect != "skip_fn_b":
            events.append(("b",))
        m18 = 1 if defect == "wrong_msg_18_nonzero" else 0
        m1c = 0 if defect == "clear_1c_on_nonzero" else init_1c
        return (g65c, init_674, m18, m1c, tuple(events))
    events = [("c",)]
    g674 = init_674 if defect == "skip_set_7a0674" else 1
    return (g65c, g674, 1, 0, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x44E0B0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    msg = machine.alloc(0x40)
    state = {"events": []}

    def on_a(e):
        state["events"].append(("a",))
        return 0

    def on_b(e):
        state["events"].append(("b",))
        return 0

    def on_c(e):
        state["events"].append(("c",))
        return 0

    machine.hook(FN_A, on_a, 0)
    machine.hook(FN_B, on_b, 0)
    machine.hook(FN_C, on_c, 0)

    rng = random.Random(args.seed)
    cases = [
        (0, 0x99, 0x88, 0x77, 0x66),
        (1, 0x99, 0x88, 0x77, 0x66),
        (0xFFFFFFFF, 1, 0, 5, 9),
    ]
    for _ in range(args.count):
        cond = rng.choice((0, 0, 1, 2, rng.getrandbits(32)))
        cases.append((cond, rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)))

    actuals = []
    for cond, i65c, i674, i18, i1c in cases:
        machine.w32(G_COND, cond)
        machine.w32(G_CLR, i65c)
        machine.w32(G_SET, i674)
        machine.w32(msg + 0x18, i18)
        machine.w32(msg + 0x1C, i1c)
        state["events"].clear()
        machine.call(FUNC, msg, limit=CALL_LIMIT)
        actuals.append((
            machine.r32(G_CLR),
            machine.r32(G_SET),
            machine.r32(msg + 0x18),
            machine.r32(msg + 0x1C),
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
