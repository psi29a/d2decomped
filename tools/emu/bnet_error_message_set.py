#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005204d0: Thread-safe first-error recorder for Battle.net account/login errors.

    cd tools/emu && .venv/bin/python bnet_error_message_set.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005204d0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005204D0
IAT_ENTER_CS = 0x006CC218
IAT_LEAVE_CS = 0x006CC214
SSTR_COPY = 0x004135D0
CS_ADDR = 0x00882004
CODE_ADDR = 0x0088201C
MSG_BUF_ADDR = 0x00881F80
MSG_MAX = 0x80
CALL_LIMIT = 20000

CLAIMS = (
    "skip_enter_cs",
    "skip_leave_cs",
    "overwrite_existing_code",
    "wrong_copy_max_len",
    "wrong_copy_dest",
    "return_zero",
)


def model(init_code, code, msg_ptr, defect=None):
    events = []
    if defect != "skip_enter_cs":
        events.append(("enter", CS_ADDR))
    out_code = init_code
    if init_code == 0 or defect == "overwrite_existing_code":
        out_code = code & 0xFFFFFFFF
        dst = 0x00881F84 if defect == "wrong_copy_dest" else MSG_BUF_ADDR
        mlen = 0x40 if defect == "wrong_copy_max_len" else MSG_MAX
        events.append(("copy", (dst, msg_ptr & 0xFFFFFFFF, mlen)))
    if defect != "skip_leave_cs":
        events.append(("leave", CS_ADDR))
    ret = 0 if defect == "return_zero" else 1
    return (ret, out_code, tuple(events))


def fixed_cases():
    return [
        (0, 6, 0x100000),
        (6, 9, 0x200000),
        (0, 0x12345678, 0x300000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        init_c = 0 if rng.random() < 0.5 else rng.randint(1, 0xFFFFFFFF)
        cases.append((init_c, rng.getrandbits(32), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5204D0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": []}

    def h_enter(e):
        state["events"].append(("enter", e.arg(0)))
        return 0, 1

    def h_leave(e):
        state["events"].append(("leave", e.arg(0)))
        return 0, 1

    def h_copy(e):
        state["events"].append(("copy", (e.arg(0), e.arg(1), e.arg(2))))
        return 0

    machine.slots[machine.r32(IAT_ENTER_CS)] = ("EnterCriticalSection", h_enter)
    machine.slots[machine.r32(IAT_LEAVE_CS)] = ("LeaveCriticalSection", h_leave)
    machine.hook(SSTR_COPY, h_copy, 3)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for init_c, code, msg_ptr in cases:
        state["events"] = []
        machine.w32(CODE_ADDR, init_c)
        eax = machine.call(FUNC, ecx=code, edx=msg_ptr, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, machine.r32(CODE_ADDR), tuple(state["events"])))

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
