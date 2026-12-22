#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004481b0: Format '<%s> ' sender prefix and forward chat line to FUN_00447b00.

    cd tools/emu && .venv/bin/python chat_format_sender_line.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004481b0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ESI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004481B0
SPRINTF = 0x006823FD
CHAT_EMIT = 0x00447B00
FMT_STR = 0x006D5834
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_format_ptr",
    "skip_sprintf_call",
    "swap_line_and_colour",
    "wrong_buf_to_emit",
    "corrupt_esi_passthrough",
    "wrong_return_value",
)


def model(sender_ptr, esi_col, line_ptr, name_col, emit_ret, defect=None):
    events = []
    if defect != "skip_sprintf_call":
        fmt = FMT_STR + 1 if defect == "wrong_format_ptr" else FMT_STR
        events.append(("sprintf", True, fmt, sender_ptr))
    a0, a1 = (name_col, line_ptr) if defect == "swap_line_and_colour" else (line_ptr, name_col)
    same_buf = defect != "wrong_buf_to_emit"
    esi_seen = (esi_col ^ 1) if defect == "corrupt_esi_passthrough" else esi_col
    events.append(("emit", same_buf, esi_seen, a0, a1))
    ret = (emit_ret ^ 1) if defect == "wrong_return_value" else emit_ret
    return (ret, tuple(events))


def fixed_cases():
    return [
        (0x00120000, 0x00000001, 0x00120100, 0x00000002, 0x11),
        (0x00120010, 0x00000005, 0x00120200, 0x00000009, 0x00),
        (0x00120020, 0xFFFFFFFF, 0x00120300, 0x00000000, 0x22),
        (0x00120030, 0x00000000, 0x00120400, 0x00000007, 0x33),
        (0x00120040, 0x12345678, 0x00120500, 0x87654321, 0x44),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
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
    ap.add_argument("--seed", type=int, default=0x4481B0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    assert machine.cstr(FMT_STR) == "<%s> "
    state = {"events": [], "buf_ptr": None, "emit_ret": 0}

    def on_sprintf(e):
        buf_ptr = e.arg(0)
        fmt_ptr = e.arg(1)
        src_ptr = e.arg(2)
        state["buf_ptr"] = buf_ptr
        state["events"].append(("sprintf", buf_ptr != 0, fmt_ptr, src_ptr))
        return 5

    def on_emit(e):
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        esi = e.mu.reg_read(UC_X86_REG_ESI)
        state["events"].append(("emit", edx == state["buf_ptr"], esi, e.arg(0), e.arg(1)))
        return state["emit_ret"]

    machine.hook(SPRINTF, on_sprintf, 0)
    machine.hook(CHAT_EMIT, on_emit, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for sender_ptr, esi_col, line_ptr, name_col, emit_ret in cases:
        state["events"].clear()
        state["buf_ptr"] = None
        state["emit_ret"] = emit_ret
        eax = machine.call(
            FUNC,
            line_ptr,
            name_col,
            regs={"eax": sender_ptr, "esi": esi_col},
            limit=CALL_LIMIT,
        )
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
