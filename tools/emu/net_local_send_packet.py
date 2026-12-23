#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052b690: Validate packet length <= 0x204 and inject into local queue with client 0.

    cd tools/emu && .venv/bin/python net_local_send_packet.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052b690
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052B690
FN_ASSERT_ADDR = 0x00408090
FN_ASSERT_LOG = 0x00408A60
FN_EXIT = 0x00681E09
FN_QS_INJECT = 0x006BF370
DAT_QS_HANDLE = 0x00882D08
FMT_ASSERT = 0x006CC837
MAX_LEN = 0x204
ASSERT_LINE = 0x217
CALL_LIMIT = 20000

CLAIMS = (
    "strict_lt_max_len",
    "compare_full_edx",
    "wrong_assert_line",
    "wrong_client_arg",
    "wrong_handle_global",
    "return_raw_inject_eax",
)


def model(buf, edx_val, qs_handle, inject_ret, defect=None):
    length = (edx_val & 0xFFFFFFFF) if defect == "compare_full_edx" else (edx_val & 0xFFFF)
    too_big = (length >= MAX_LEN) if defect == "strict_lt_max_len" else (length > MAX_LEN)
    if too_big:
        line = (ASSERT_LINE + 1) if defect == "wrong_assert_line" else ASSERT_LINE
        return ("assert", line, FMT_ASSERT, 0xFFFFFFFF)
    handle = (qs_handle ^ 1) if defect == "wrong_handle_global" else qs_handle
    client = 1 if defect == "wrong_client_arg" else 0
    ret = (
        (inject_ret & 0xFFFFFFFF)
        if defect == "return_raw_inject_eax"
        else (1 if (inject_ret & 0xFFFFFFFF) != 0 else 0)
    )
    return ("inject", handle & 0xFFFFFFFF, buf & 0xFFFFFFFF, edx_val & 0xFFFF, client, ret)


def fixed_cases():
    return [
        (0x11110000, 0x0000, 0x55AA0001, 0),
        (0x11110004, 0x0001, 0x55AA0002, 1),
        (0x11110008, 0x0204, 0x55AA0003, 7),
        (0x1111000C, 0xFFFF0204, 0x55AA0004, 0x80000000),
        (0x11110010, 0x0205, 0x55AA0005, 1),
        (0x11110014, 0xFFFF, 0x55AA0006, 0),
        (0x11110018, 0x00010010, 0x55AA0007, 0xFFFFFFFF),
        (0x1111001C, 0x00000203, 0x55AA0008, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        hi = rng.choice((0, 0x0001, 0xFFFF, rng.getrandbits(16)))
        lo = rng.choice((0, 1, 0x203, 0x204, 0x205, 0xFFFF, rng.randint(0, 0x400)))
        edx_val = (hi << 16) | lo
        inject_ret = rng.choice((0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF))
        cases.append((rng.getrandbits(32), edx_val, rng.getrandbits(32), inject_ret))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52B690)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"inject_ret": 0, "event": None, "log": None, "inject_args": None}

    def h_assert_addr(e):
        return 0xCAFEBABE

    def h_assert_log(e):
        state["log"] = (e.arg(0), e.arg(1), e.arg(2))
        return 0

    def h_exit(e):
        fmt, _caller, line = state["log"]
        state["event"] = ("assert", line, fmt, e.arg(0))
        e.mu.emu_stop()
        return 0

    def h_qs_inject(e):
        state["inject_args"] = (e.arg(0), e.arg(1), e.arg(2), e.arg(3))
        return state["inject_ret"]

    machine.hook(FN_ASSERT_ADDR, h_assert_addr, 0)
    machine.hook(FN_ASSERT_LOG, h_assert_log, 0)
    machine.hook(FN_EXIT, h_exit, 0)
    machine.hook(FN_QS_INJECT, h_qs_inject, 4)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for buf, edx_val, qs_handle, inject_ret in cases:
        state["inject_ret"] = inject_ret & 0xFFFFFFFF
        state["event"] = None
        state["log"] = None
        state["inject_args"] = None
        machine.w32(DAT_QS_HANDLE, qs_handle & 0xFFFFFFFF)
        eax = machine.call(FUNC, ecx=buf, edx=edx_val, limit=CALL_LIMIT)
        if state["event"] is not None:
            actuals.append(state["event"])
        else:
            h, b_arg, ln, cl = state["inject_args"]
            actuals.append(("inject", h, b_arg, ln, cl, eax & 0xFFFFFFFF))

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
