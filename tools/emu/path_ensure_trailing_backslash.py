#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00406b20: Ensure a NUL-terminated path buffer ends with a backslash.

    cd tools/emu && .venv/bin/python path_ensure_trailing_backslash.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00406b20
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00406B20
STRLEN_FN = 0x00413750
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_buf_check",
    "skip_zero_size_check",
    "always_append_backslash",
    "off_by_one_room_check",
    "omit_nul_terminator",
    "wrong_separator_char",
)


def fixed_cases():
    return [
        (False, b"abc", 10),
        (True, b"abc", 0),
        (True, b"abc\\", 5),
        (True, b"abc", 4),
        (True, b"abc", 5),
        (True, b"", 1),
        (True, b"", 2),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        has_buf = rng.choice((False, True, True, True))
        slen = rng.randint(0, 12)
        s = bytes(rng.choice(b"abc123_\\") for _ in range(slen))
        sz = rng.choice((0, slen + 1, slen + 2, slen + 3, 20))
        out.append((has_buf, s, sz))
    return out


def model(has_buf, text, size, defect=None):
    sentinel = b"\xAA" * 24
    buf = bytearray(text + b"\x00" + sentinel)[:24]
    called = False
    if not has_buf:
        if defect == "skip_null_buf_check":
            called = True
        return (0, bytes(buf), called)
    if size == 0:
        if defect == "skip_zero_size_check":
            called = True
        return (0, bytes(buf), called)
    called = True
    n = len(text)
    if defect != "always_append_backslash" and n > 0 and buf[n - 1] == 0x5C:
        return (1, bytes(buf), called)
    needed = (n + 2) if defect == "off_by_one_room_check" else (n + 1)
    if needed == size:
        return (0, bytes(buf), called)
    buf[n] = 0x2F if defect == "wrong_separator_char" else 0x5C
    if defect != "omit_nul_terminator":
        buf[n + 1] = 0
    return (1, bytes(buf), called)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x406B20)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    buf_addr = machine.alloc(0x40)
    state = {"called": False}

    def on_strlen(e):
        state["called"] = True
        p = e.arg(0)
        return len(e.cstr(p)) if p else 0

    machine.hook(STRLEN_FN, on_strlen, 1)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for has_buf, text, size in cases:
        init = (text + b"\x00" + b"\xAA" * 24)[:24]
        machine.mu.mem_write(buf_addr, init)
        state["called"] = False
        eax = machine.call(
            FUNC,
            ecx=(buf_addr if has_buf else 0),
            edx=size,
            limit=CALL_LIMIT,
        )
        actuals.append((eax & 0xFFFFFFFF, machine.read(buf_addr, 24), state["called"]))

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
