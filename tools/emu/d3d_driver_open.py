#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006b55e0: Direct3D driver open slot (+0x0c) with cutscene guard and COM mode call.

    cd tools/emu && .venv/bin/python d3d_driver_open.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b55e0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ESI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006B55E0
INIT_FN = 0x006B4FD0
CLEAR_FN = 0x006B3800
G_CUTSCENE = 0x00970E40
G_CFG_PTR = 0x007C9148
G_COM_OBJ = 0x00970E68
STUB_VFN = 0x00401000
CALL_LIMIT = 20000

CLAIMS = (
    "ignore_cutscene_flag",
    "return_1_on_init_fail",
    "skip_clear_call",
    "invert_mode_flag",
    "wrong_zero_mode_arg",
    "wrong_middle_arg",
)


def model(cutscene, a0, a1, init_ret, cfg_flag, com_obj, defect=None):
    events = []
    if cutscene != 0 and defect != "ignore_cutscene_flag":
        return 1, tuple(events)
    events.append(("init", a0, a1))
    if init_ret == 0:
        return (1 if defect == "return_1_on_init_fail" else 0), tuple(events)
    if defect != "skip_clear_call":
        events.append(("clear",))
    nonzero = (cfg_flag == 0) if defect == "invert_mode_flag" else (cfg_flag != 0)
    mode = 1 if nonzero else (8 if defect == "wrong_zero_mode_arg" else 9)
    mid = 1 if defect == "wrong_middle_arg" else 0
    events.append(("vfn", com_obj, mid, mode))
    return 1, tuple(events)


def fixed_cases(com_obj):
    return [
        (1, 0x10, 0x20, 1, 0, com_obj),
        (0, 0x10, 0x20, 0, 0, com_obj),
        (0, 0x10, 0x20, 1, 0, com_obj),
        (0, 0x10, 0x20, 1, 1, com_obj),
        (0, 0x33, 0x44, 5, 0x80, com_obj),
    ]


def gen_cases(count, seed, com_obj):
    rng = random.Random(seed)
    cases = list(fixed_cases(com_obj))
    for _ in range(count):
        cutscene = rng.choice((0, 0, 0, 1, 2))
        a0 = rng.randint(0, 0xFFFF)
        a1 = rng.randint(0, 0xFFFF)
        init_ret = rng.choice((0, 1, 1, 3))
        cfg_flag = rng.choice((0, 0, 1, 0x10))
        cases.append((cutscene, a0, a1, init_ret, cfg_flag, com_obj))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6B55E0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    cfg = machine.alloc(0x20)
    cfg_view = machine.view("d3d_config", cfg)
    com_obj = machine.alloc(0x10)
    vtable = machine.alloc(0x40)
    machine.w32(G_CFG_PTR, cfg)
    machine.w32(G_COM_OBJ, com_obj)
    machine.w32(com_obj, vtable)
    machine.w32(vtable + 0x2C, STUB_VFN)
    state = {"init_ret": 0, "events": []}

    def hook_init(e):
        esi = e.mu.reg_read(UC_X86_REG_ESI)
        eax = e.mu.reg_read(UC_X86_REG_EAX)
        state["events"].append(("init", esi, eax))
        return state["init_ret"]

    def hook_clear(_e):
        state["events"].append(("clear",))
        return 0

    def hook_vfn(e):
        state["events"].append(("vfn", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    machine.hook(INIT_FN, hook_init, 0)
    machine.hook(CLEAR_FN, hook_clear, 0)
    machine.hook(STUB_VFN, hook_vfn, 3)

    cases = gen_cases(args.count, args.seed, com_obj)
    actuals = []
    for cutscene, a0, a1, init_ret, cfg_flag, _com in cases:
        state["init_ret"] = init_ret
        state["events"].clear()
        machine.w32(G_CUTSCENE, cutscene)
        cfg_view.mode_flag = cfg_flag
        ret = machine.call(FUNC, ecx=a0, edx=a1, limit=CALL_LIMIT)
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
