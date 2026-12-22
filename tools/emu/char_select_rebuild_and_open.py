#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0043b4c0: Encode selected char-select line as UTF-8, rebuild list, teardown screen, and open.

    cd tools/emu && .venv/bin/python char_select_rebuild_and_open.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043b4c0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0043B4C0
DAT_BOX = 0x007799E8
BUF_NAME = 0x00779C88
GET_SEL = 0x004FBB30
COPY_STR = 0x005263E0
REBUILD = 0x0043ADB0
TEARDOWN = 0x0043A650
CHECK_OPEN = 0x00431A60
OPEN_FN = 0x0043A950
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_box_global",
    "wrong_copy_size",
    "skip_rebuild_call",
    "skip_teardown_call",
    "invert_open_branch",
    "wrong_else_return",
)


def model(box_ptr, sel_ptr, arg, check_ret, open_ret, defect=None):
    events = [
        ("get_sel", 0 if defect == "wrong_box_global" else box_ptr),
        ("copy", BUF_NAME, sel_ptr, 0x80 if defect == "wrong_copy_size" else 0x100),
    ]
    if defect != "skip_rebuild_call":
        events.append(("rebuild", BUF_NAME))
    if defect != "skip_teardown_call":
        events.append(("teardown",))
    events.append(("check", arg))
    take_open = bool(check_ret)
    if defect == "invert_open_branch":
        take_open = not take_open
    if take_open:
        events.append(("open", arg))
        ret = open_ret
    else:
        ret = 0 if defect == "wrong_else_return" else 1
    return (tuple(events), ret)


def fixed_cases():
    return [
        (0x1001, 0x2001, 0x3001, 0, 0x77),
        (0x1002, 0x2002, 0x3002, 1, 0x88),
        (0x1003, 0, 0x3003, 5, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice([0, 1, rng.randint(2, 10)]),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x43B4C0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "sel": 0, "chk": 0, "open_ret": 0}

    def on_get_sel(e):
        state["events"].append(("get_sel", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["sel"]

    def on_copy(e):
        state["events"].append((
            "copy",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
        ))
        return 0

    def on_rebuild(e):
        state["events"].append(("rebuild", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_teardown(e):
        state["events"].append(("teardown",))
        return 0

    def on_check(e):
        state["events"].append(("check", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["chk"]

    def on_open(e):
        state["events"].append(("open", e.arg(0)))
        return state["open_ret"]

    machine.hook(GET_SEL, on_get_sel, 0)
    machine.hook(COPY_STR, on_copy, 1)
    machine.hook(REBUILD, on_rebuild, 0)
    machine.hook(TEARDOWN, on_teardown, 0)
    machine.hook(CHECK_OPEN, on_check, 0)
    machine.hook(OPEN_FN, on_open, 1)

    cases = gen_cases(args.count, args.seed)
    observed = []
    for box_ptr, sel_ptr, arg, chk, open_ret in cases:
        state["events"].clear()
        state["sel"] = sel_ptr
        state["chk"] = chk
        state["open_ret"] = open_ret
        machine.w32(DAT_BOX, box_ptr)

        ret = machine.call(FUNC, arg, limit=CALL_LIMIT)
        got = (tuple(state["events"]), ret)
        want = model(box_ptr, sel_ptr, arg, chk, open_ret)
        assert got == want, f"mismatch: {got} != {want}"
        observed.append(got)

    print(f"OK: {len(cases)} cases matched FUN_{FUNC:08x}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*case, defect=claim) != obs
                for case, obs in zip(cases, observed)
            )
            assert caught, f"mutation {claim} was not caught"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
