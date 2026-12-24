#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006bbb90: Release Direct3D mesh texture handles.

    cd tools/emu && .venv/bin/python d3d_mesh_textures_release.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006bbb90
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006BBB90
FN_REL_MAIN = 0x006BB390
FN_REL_SUB = 0x006BAD70
MGR_MAIN = 0x0096FC9C
MGR_SUB = 0x0096FC80
CALL_LIMIT = 20000

CLAIMS = (
    "allow_zero_main_tex",
    "no_minus_one_main",
    "wrong_main_mgr",
    "allow_zero_sub_tex",
    "no_minus_one_sub",
    "skip_sub_loop",
)


def s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v >= 0x8000 else v


def model(main_w, sub_ws, defect=None):
    events = []
    mw = s16(main_w)
    cond_m = (mw >= 0) if defect == "allow_zero_main_tex" else (mw > 0)
    if cond_m:
        idx = mw if defect == "no_minus_one_main" else (mw - 1)
        mgr = MGR_SUB if defect == "wrong_main_mgr" else MGR_MAIN
        events.append(("main", mgr, idx & 0xFFFFFFFF))
    if defect != "skip_sub_loop":
        for sw_raw in sub_ws:
            sw = s16(sw_raw)
            cond_s = (sw >= 0) if defect == "allow_zero_sub_tex" else (sw > 0)
            if cond_s:
                idx = sw if defect == "no_minus_one_sub" else (sw - 1)
                events.append(("sub", MGR_SUB, idx & 0xFFFFFFFF))
    return tuple(events)


def fixed_cases():
    return [
        (0, []),
        (-1, [0, -2, 1, 5]),
        (3, [0, 2, -1, 4]),
        (1, [1]),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        mw = rng.choice([-2, -1, 0, 1, 5, 100])
        n = rng.randint(0, 6)
        subs = [rng.choice([-1, 0, 1, 2, 10, 50]) for _ in range(n)]
        cases.append((mw, subs))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6BBB90)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    obj = machine.alloc(0x80)
    arr = machine.alloc(0x14 * 16)
    obj_view = machine.view("d3d_mesh_textures", obj)
    state = {"events": []}

    def on_main(e):
        state["events"].append(("main", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_sub(e):
        state["events"].append(("sub", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    machine.hook(FN_REL_MAIN, on_main, 0)
    machine.hook(FN_REL_SUB, on_sub, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for main_w, sub_ws in cases:
        state["events"].clear()
        obj_view.main_handle = s16(main_w)
        obj_view.sub_count = len(sub_ws)
        obj_view.sub_entries = arr
        for i, sw in enumerate(sub_ws):
            entry = machine.view("d3d_mesh_texture_entry", arr + i * 0x14)
            entry.handle = s16(sw)
        machine.call(FUNC, ecx=obj, limit=CALL_LIMIT)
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
