#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0050f820: Allocate a GL cache slot via FUN_0050f5f0, evict via FUN_0050f6d0 on miss, or assert line 0x8b.

    cd tools/emu && .venv/bin/python gl_cache_alloc_slot_or_die.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050f820
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0050F820
FN_TRY_ALLOC = 0x0050F5F0
FN_EVICT = 0x0050F6D0
FN_ASSERT_ADDR = 0x00408090
FN_ASSERT_LOG = 0x00408A60
FN_EXIT = 0x00681E09
FMT_ASSERT = 0x006CC837
ASSERT_LINE = 0x8B
CALL_LIMIT = 20000

CLAIMS = (
    "always_evict_before_first",
    "skip_evict_call",
    "skip_second_try",
    "wrong_assert_line",
    "return_zero_instead_of_assert",
    "wrong_cache_arg",
)


def model(cache_ptr, first_ret, second_ret, defect=None):
    c = (cache_ptr ^ 1) if defect == "wrong_cache_arg" else (cache_ptr & 0xFFFFFFFF)
    calls = []
    if defect == "always_evict_before_first":
        calls.append(("evict", c))
    calls.append(("try", c))
    if (first_ret & 0xFFFFFFFF) != 0:
        return ("ok", first_ret & 0xFFFFFFFF, tuple(calls))

    if defect != "skip_evict_call":
        calls.append(("evict", c))
    if defect != "skip_second_try":
        calls.append(("try", c))
        if (second_ret & 0xFFFFFFFF) != 0:
            return ("ok", second_ret & 0xFFFFFFFF, tuple(calls))

    if defect == "return_zero_instead_of_assert":
        return ("ok", 0, tuple(calls))
    line = (ASSERT_LINE + 1) if defect == "wrong_assert_line" else ASSERT_LINE
    return ("assert", line, FMT_ASSERT, 0xFFFFFFFF, tuple(calls))


def fixed_cases():
    return [
        (0x10001000, 0x00000001, 0x00000000),
        (0x10002000, 0xDEADBEEF, 0xCAFEBABE),
        (0x10003000, 0x00000000, 0x00000042),
        (0x10004000, 0x00000000, 0x80000000),
        (0x10005000, 0x00000000, 0x00000000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cache = rng.getrandbits(32)
        mode = rng.choice((0, 1, 2))
        if mode == 0:
            r1, r2 = rng.randint(1, 0xFFFFFFFF), rng.getrandbits(32)
        elif mode == 1:
            r1, r2 = 0, rng.randint(1, 0xFFFFFFFF)
        else:
            r1, r2 = 0, 0
        cases.append((cache, r1, r2))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x50F820)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"rets": [], "log": None, "event": None}
    calls = []

    def h_try(e):
        eax = e.mu.reg_read(emu.UC_X86_REG_EAX) & 0xFFFFFFFF
        calls.append(("try", eax))
        return state["rets"].pop(0)

    def h_evict(e):
        ecx = e.mu.reg_read(emu.UC_X86_REG_ECX) & 0xFFFFFFFF
        calls.append(("evict", ecx))
        return 0

    def h_assert_addr(e):
        return 0xCAFEBABE

    def h_assert_log(e):
        state["log"] = (e.arg(0), e.arg(1), e.arg(2))
        return 0

    def h_exit(e):
        fmt, _caller, line = state["log"]
        state["event"] = ("assert", line, fmt, e.arg(0), tuple(calls))
        e.mu.emu_stop()
        return 0

    machine.hook(FN_TRY_ALLOC, h_try, 0)
    machine.hook(FN_EVICT, h_evict, 0)
    machine.hook(FN_ASSERT_ADDR, h_assert_addr, 0)
    machine.hook(FN_ASSERT_LOG, h_assert_log, 0)
    machine.hook(FN_EXIT, h_exit, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for cache_ptr, r1, r2 in cases:
        calls.clear()
        state["rets"] = [r1 & 0xFFFFFFFF, r2 & 0xFFFFFFFF]
        state["log"] = None
        state["event"] = None
        eax = machine.call(FUNC, ecx=cache_ptr, limit=CALL_LIMIT)
        if state["event"] is not None:
            actuals.append(state["event"])
        else:
            actuals.append(("ok", eax & 0xFFFFFFFF, tuple(calls)))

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
