#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0065c560: Assert 16-bit size == 0x60 and copy 96 quest flag bytes from *src_holder to dst.

    cd tools/emu && .venv/bin/python quest_flags_copy_96.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0065c560
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0065C560
FN_ASSERT_ADDR = 0x00408090
FN_ASSERT_LOG = 0x00408A60
FN_EXIT = 0x00681E09
FMT_ASSERT = 0x006CC837
EXPECTED_SIZE = 0x60
ASSERT_LINE = 0x84
CALL_LIMIT = 20000

CLAIMS = (
    "compare_full_size_dword",
    "wrong_assert_line",
    "wrong_copy_len",
    "direct_src_not_deref",
    "wrong_expected_size",
    "skip_copy",
)


def model(src_bytes, holder_bytes, dst_init, size_arg, defect=None):
    exp_sz = 0x5C if defect == "wrong_expected_size" else EXPECTED_SIZE
    checked = (size_arg & 0xFFFFFFFF) if defect == "compare_full_size_dword" else (size_arg & 0xFFFF)
    if checked != exp_sz:
        line = (ASSERT_LINE + 1) if defect == "wrong_assert_line" else ASSERT_LINE
        return ("assert", line, FMT_ASSERT, 0xFFFFFFFF)
    if defect == "skip_copy":
        return ("ok", dst_init)
    src = holder_bytes if defect == "direct_src_not_deref" else src_bytes
    n = 0x5C if defect == "wrong_copy_len" else EXPECTED_SIZE
    out = bytearray(dst_init)
    out[:n] = src[:n]
    return ("ok", bytes(out))


def fixed_cases():
    s1 = bytes((i * 7 + 3) & 0xFF for i in range(0x64))
    d1 = bytes([0xAA] * 0x64)
    return [
        (s1, d1, 0x00000060),
        (s1, d1, 0xFFFF0060),
        (s1, d1, 0x0000005F),
        (s1, d1, 0x00000061),
        (s1, d1, 0x00000000),
        (bytes(range(0x64)), bytes([0x55] * 0x64), 0x12340060),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        src = rng.randbytes(0x64)
        dst = rng.randbytes(0x64)
        hi = rng.choice((0, 0x0001, 0xFFFF, rng.getrandbits(16)))
        lo = rng.choice((0x60, 0x60, 0x5C, 0x5F, 0x61, 0))
        cases.append((src, dst, (hi << 16) | lo))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x65C560)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"log": None, "event": None}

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

    machine.hook(FN_ASSERT_ADDR, h_assert_addr, 0)
    machine.hook(FN_ASSERT_LOG, h_assert_log, 0)
    machine.hook(FN_EXIT, h_exit, 0)

    holder_buf = machine.alloc(0x80)
    src_buf = machine.alloc(0x80)
    dst_buf = machine.alloc(0x80)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    model_inputs = []
    for src_bytes, dst_init, size_arg in cases:
        state["log"] = None
        state["event"] = None
        machine.mu.mem_write(holder_buf, bytes([0xCC] * 0x64))
        machine.w32(holder_buf, src_buf)
        holder_bytes = bytes(machine.mu.mem_read(holder_buf, 0x64))
        machine.mu.mem_write(src_buf, src_bytes)
        machine.mu.mem_write(dst_buf, dst_init)
        machine.call(FUNC, holder_buf, dst_buf, size_arg, 0xDEADBEEF, limit=CALL_LIMIT)
        if state["event"] is not None:
            actuals.append(state["event"])
        else:
            out = bytes(machine.mu.mem_read(dst_buf, 0x64))
            actuals.append(("ok", out))
        model_inputs.append((src_bytes, holder_bytes, dst_init, size_arg))

    for idx, (inp, act) in enumerate(zip(model_inputs, actuals, strict=True)):
        exp = model(*inp)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*inp, defect=defect)
                for inp, act in zip(model_inputs, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
