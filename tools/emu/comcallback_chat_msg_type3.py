#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004484e0: ComCallback chat message handler dispatching type 3.

    cd tools/emu && .venv/bin/python comcallback_chat_msg_type3.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004484e0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004484E0
CONVERT = 0x00526E40
PROCESS = 0x00446A90
DISPATCH = 0x0043E610
BUF_BYTES = 0x480
MAX_CHARS = 0x240
MSG_TYPE = 3
CALL_LIMIT = 20000

CLAIMS = (
    "buf_not_zeroed",
    "wrong_max_chars",
    "use_first_arg",
    "skip_process",
    "wrong_dispatch_type",
    "wrong_return",
)


def model(arg0, arg1, defect=None):
    zeroed = False if defect == "buf_not_zeroed" else True
    src = arg0 if defect == "use_first_arg" else arg1
    max_c = MAX_CHARS - 1 if defect == "wrong_max_chars" else MAX_CHARS
    mtype = 1 if defect == "wrong_dispatch_type" else MSG_TYPE
    events = [("convert", zeroed, src, max_c)]
    if defect != "skip_process":
        events.append(("process", True))
    events.append(("dispatch", True, mtype))
    ret = 0 if defect == "wrong_return" else 1
    return (ret, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4484E0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "buf": None}

    def on_convert(e):
        buf = e.mu.reg_read(UC_X86_REG_ECX)
        state["buf"] = buf
        zeroed = e.read(buf, BUF_BYTES) == (b"\x00" * BUF_BYTES)
        state["events"].append(("convert", zeroed, e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return buf

    def on_process(e):
        state["events"].append(("process", e.arg(0) == state["buf"]))
        return 0

    def on_dispatch(e):
        state["events"].append((
            "dispatch",
            e.mu.reg_read(UC_X86_REG_ECX) == state["buf"],
            e.mu.reg_read(UC_X86_REG_EDX),
        ))
        return 0

    machine.hook(CONVERT, on_convert, 1)
    machine.hook(PROCESS, on_process, 1)
    machine.hook(DISPATCH, on_dispatch, 0)

    rng = random.Random(args.seed)
    cases = [
        (0x11111111, 0x22222222),
        (0, 0x33333333),
        (0x44444444, 0),
        (0xDEADBEEF, 0xCAFEBABE),
    ]
    for _ in range(args.count):
        cases.append((rng.getrandbits(32), rng.getrandbits(32)))

    actuals = []
    for arg0, arg1 in cases:
        state["events"].clear()
        state["buf"] = None
        eax = machine.call(FUNC, arg0, arg1, limit=CALL_LIMIT)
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
