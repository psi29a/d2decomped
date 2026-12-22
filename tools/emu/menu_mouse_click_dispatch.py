#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0047d7f0: Menu mouse-click dispatcher updating DAT_007bc938/DAT_007bc948 and msg status fields.

    cd tools/emu && .venv/bin/python menu_mouse_click_dispatch.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0047d7f0
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0047D7F0
FN_QUERY = 0x0047D520
FN_DISPATCH = 0x0047D670
FN_NOTIFY = 0x00420290
G_SEL = 0x007BC938
G_FLAG = 0x007BC948
CALL_LIMIT = 20000

CLAIMS = (
    "store_minus_one",
    "skip_store_sel",
    "swap_xy",
    "skip_global_flag",
    "skip_msg_fields",
    "skip_notify",
)


def model(msg_addr, x16, y16, init_sel, qret, defect=None):
    events = [("query",)]
    q = qret & 0xFFFFFFFF
    if defect == "store_minus_one":
        sel = q
    elif defect == "skip_store_sel":
        sel = init_sel
    else:
        sel = init_sel if q == 0xFFFFFFFF else q
    ax, cx = (y16, x16) if defect == "swap_xy" else (x16, y16)
    events.append(("dispatch", ax, cx))
    if defect != "skip_notify":
        events.append(("notify", msg_addr))
    gflag = 0 if defect == "skip_global_flag" else 1
    m18, m1c = (0, 0x99) if defect == "skip_msg_fields" else (1, 0)
    return (sel, gflag, m18, m1c, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x47D7F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    msg = machine.alloc(0x40)
    state = {"events": [], "qret": 0}

    def on_query(e):
        state["events"].append(("query",))
        return state["qret"]

    def on_dispatch(e):
        state["events"].append(("dispatch", e.mu.reg_read(UC_X86_REG_EAX), e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_notify(e):
        state["events"].append(("notify", e.arg(0)))
        return 0

    machine.hook(FN_QUERY, on_query, 0)
    machine.hook(FN_DISPATCH, on_dispatch, 0)
    machine.hook(FN_NOTIFY, on_notify, 1)

    rng = random.Random(args.seed)
    cases = [
        (msg, 10, 20, 0x1234, 0xFFFFFFFF),
        (msg, 300, 400, 0x1234, 5),
        (msg, 0xFFFF, 0x0001, 0x5678, 0),
    ]
    for _ in range(args.count):
        qret = 0xFFFFFFFF if rng.random() < 0.35 else rng.getrandbits(32)
        cases.append((msg, rng.randint(0, 0xFFFF), rng.randint(0, 0xFFFF), rng.getrandbits(32), qret))

    actuals = []
    for maddr, x16, y16, isel, qret in cases:
        machine.mu.mem_write(maddr + 0x0C, struct.pack("<HH", x16, y16))
        machine.w32(maddr + 0x18, 0)
        machine.w32(maddr + 0x1C, 0x99)
        machine.w32(G_SEL, isel)
        machine.w32(G_FLAG, 0)
        state["events"].clear()
        state["qret"] = qret
        machine.call(FUNC, maddr, limit=CALL_LIMIT)
        actuals.append((
            machine.r32(G_SEL),
            machine.r32(G_FLAG),
            machine.r32(maddr + 0x18),
            machine.r32(maddr + 0x1C),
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
