#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052a640: Check whether the BNCS socket/connection is active.

    cd tools/emu && .venv/bin/python bncs_socket_is_connected.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052a640
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052A640
HELPER_CHECK = 0x0052B7E0
IAT_ENTER_CS = 0x006CC218
IAT_LEAVE_CS = 0x006CC214
G_INIT_FLAG = 0x00882B34
G_CS = 0x00882CE8
G_CONNECTED = 0x00882D04
CALL_LIMIT = 20000

CLAIMS = (
    "return_raw_helper_ret",
    "skip_helper_check",
    "skip_init_flag_check",
    "skip_enter_cs",
    "skip_leave_cs",
    "wrong_cs_address",
)


def model(helper_ret, init_flag, connected_val, defect=None):
    events = [("helper",)]
    if helper_ret != 0 and defect != "skip_helper_check":
        ret = helper_ret if defect == "return_raw_helper_ret" else 1
        return (ret, tuple(events))
    if init_flag == 0 and defect != "skip_init_flag_check":
        return (0, tuple(events))
    cs = (G_CS + 4) if defect == "wrong_cs_address" else G_CS
    if defect != "skip_enter_cs":
        events.append(("enter_cs", cs))
    if defect != "skip_leave_cs":
        events.append(("leave_cs", cs))
    return (connected_val, tuple(events))


def fixed_cases():
    return [
        (1, 0, 0),
        (0x42, 1, 7),
        (0, 0, 1),
        (0, 1, 0),
        (0, 1, 0x12345678),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((0, 0, 1, 2, rng.getrandbits(32))),
            rng.choice((0, 1, 2)),
            rng.choice((0, 1, rng.getrandbits(32))),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52A640)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    enter_stub = 0x0052A680
    leave_stub = 0x0052A690
    machine.w32(IAT_ENTER_CS, enter_stub)
    machine.w32(IAT_LEAVE_CS, leave_stub)
    state = {"events": [], "helper_ret": 0}

    def on_helper(e):
        state["events"].append(("helper",))
        return state["helper_ret"]

    def on_enter(e):
        state["events"].append(("enter_cs", e.arg(0)))
        return 0

    def on_leave(e):
        state["events"].append(("leave_cs", e.arg(0)))
        return 0

    machine.hook(HELPER_CHECK, on_helper, 0)
    machine.hook(enter_stub, on_enter, 1)
    machine.hook(leave_stub, on_leave, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for helper_ret, init_flag, connected_val in cases:
        machine.w32(G_INIT_FLAG, init_flag)
        machine.w32(G_CONNECTED, connected_val)
        state["events"].clear()
        state["helper_ret"] = helper_ret
        eax = machine.call(FUNC, limit=CALL_LIMIT)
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
