#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052adc0: Checked local D2Net send asserting 16-bit length <= 0x204.

    cd tools/emu && .venv/bin/python d2net_local_send_checked.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052adc0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052ADC0
ASSERT_FMT = 0x00408090
ASSERT_LOG = 0x00408A60
LOCAL_SEND = 0x0052B690
EXIT_FN = 0x00681E09
EMPTY_STR = 0x006CC837
MAX_LEN = 0x204
ASSERT_LINE = 0x1C6
CALL_LIMIT = 5000

CLAIMS = (
    "off_by_one_max_len",
    "signed_len_cmp",
    "use_full_edx_not_dx",
    "wrong_line_number",
    "wrong_exit_code",
    "wrong_send_buf",
)


def s16(v):
    v &= 0xFFFF
    return v - 0x10000 if (v & 0x8000) else v


def model(edx_in, buf, send_ret, fmt_ret, defect=None):
    dx = edx_in & 0xFFFF
    if defect == "off_by_one_max_len":
        too_big = dx >= MAX_LEN
    elif defect == "signed_len_cmp":
        too_big = s16(dx) > MAX_LEN
    elif defect == "use_full_edx_not_dx":
        too_big = (edx_in & 0xFFFFFFFF) > MAX_LEN
    else:
        too_big = dx > MAX_LEN

    if too_big:
        line = ASSERT_LINE - 1 if defect == "wrong_line_number" else ASSERT_LINE
        code = 1 if defect == "wrong_exit_code" else 0xFFFFFFFF
        return (
            None,
            (
                ("fmt", line),
                ("log", EMPTY_STR, fmt_ret, line),
                ("exit", code),
            ),
        )
    passed_buf = 0 if defect == "wrong_send_buf" else buf
    return (send_ret & 0xFFFFFFFF, (("send", passed_buf, edx_in & 0xFFFFFFFF),))


def fixed_cases():
    return [
        (0x00000000, 0x1000, 1, 0x2222),
        (0x00000204, 0x1004, 0, 0x2222),
        (0x00000205, 0x1008, 1, 0x3333),
        (0x00008000, 0x100C, 1, 0x4444),
        (0x00010010, 0x1010, 7, 0x5555),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        hi = rng.choice((0, 0, 0x00010000, rng.getrandbits(16) << 16))
        lo = rng.choice((0, 1, 0x203, 0x204, 0x205, 0x8000, rng.getrandbits(16)))
        out.append((
            hi | lo,
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52ADC0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "send_ret": 0, "fmt_ret": 0, "exited": False}

    def on_fmt(e):
        state["events"].append(("fmt", e.arg(0)))
        return state["fmt_ret"]

    def on_log(e):
        state["events"].append(("log", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_exit(e):
        state["events"].append(("exit", e.arg(0)))
        state["exited"] = True
        e.mu.emu_stop()
        return 0

    def on_send(e):
        state["events"].append((
            "send",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
        ))
        return state["send_ret"]

    machine.hook(ASSERT_FMT, on_fmt, 0)
    machine.hook(ASSERT_LOG, on_log, 0)
    machine.hook(EXIT_FN, on_exit, 0)
    machine.hook(LOCAL_SEND, on_send, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for edx_in, buf, send_ret, fmt_ret in cases:
        state["events"].clear()
        state["send_ret"] = send_ret
        state["fmt_ret"] = fmt_ret
        state["exited"] = False
        eax = machine.call(FUNC, buf, edx=edx_in, limit=CALL_LIMIT)
        ret = None if state["exited"] else (eax & 0xFFFFFFFF)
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
