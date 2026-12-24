#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00442ae0: Validate non-null C-string ECX and return pointer immediately after its NUL.

    cd tools/emu && .venv/bin/python cstr_after_nul.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00442ae0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00442AE0
ASSERT_CALLER = 0x00408090
ASSERT_FAIL = 0x00408A60
EXIT_PROC = 0x00681E09
ERR_TAG = 0x006CC837
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_check",
    "wrong_assert_line",
    "wrong_err_tag",
    "wrong_exit_code",
    "return_nul_ptr_not_after",
    "return_start_plus_one",
)


def model(has_str, buf_addr, text_bytes, defect=None):
    if not has_str and defect != "skip_null_check":
        line = 0xAE if defect == "wrong_assert_line" else 0xAD
        tag = 0 if defect == "wrong_err_tag" else ERR_TAG
        code = 0 if defect == "wrong_exit_code" else 0xFFFFFFFF
        return (None, (("assert", tag, 0x1234, line), ("exit", code)))
    base = buf_addr if has_str else 0
    if defect == "return_nul_ptr_not_after":
        return ((base + len(text_bytes)) & 0xFFFFFFFF, ())
    if defect == "return_start_plus_one":
        return ((base + 1) & 0xFFFFFFFF, ())
    return ((base + len(text_bytes) + 1) & 0xFFFFFFFF, ())


def fixed_cases():
    return [
        (False, b""),
        (True, b""),
        (True, b"a"),
        (True, b"hello world"),
        (True, b"Diablo II 1.14d"),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    alpha = b"abcdefghijklmnopqrstuvwxyz0123456789 _-/"
    for _ in range(count):
        n = rng.randint(0, 40)
        s = bytes(rng.choice(alpha) for _ in range(n))
        cases.append((rng.choice((False, True, True)), s))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x442AE0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    buf = machine.alloc(0x80)
    state = {"events": [], "exited": False}

    def on_caller(_e):
        return 0x1234

    def on_assert(e):
        state["events"].append(("assert", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_exit(e):
        state["events"].append(("exit", e.arg(0)))
        state["exited"] = True
        e.mu.emu_stop()
        return 0

    machine.hook(ASSERT_CALLER, on_caller, 0)
    machine.hook(ASSERT_FAIL, on_assert, 0)
    machine.hook(EXIT_PROC, on_exit, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_str, text_bytes in cases:
        machine.mu.mem_write(buf, text_bytes + b"\x00" + b"XYZ")
        state["events"].clear()
        state["exited"] = False
        eax = machine.call(FUNC, ecx=(buf if has_str else 0), limit=CALL_LIMIT)
        ret = None if state["exited"] else (eax & 0xFFFFFFFF)
        actuals.append((ret, tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c[0], buf, c[1])
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(c[0], buf, c[1], defect=defect)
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
