#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004040b0: Ensure trailing separator on crash root path and append BlizzardError.

    cd tools/emu && .venv/bin/python crash_path_append_blizzerr.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004040b0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004040B0
FN_APPEND = 0x00404110
STR_BLIZZERR = 0x006FF940
CALL_LIMIT = 40000

CLAIMS = (
    "wrong_len_limit_check",
    "append_slash_on_empty",
    "append_slash_after_fwd_slash",
    "append_slash_after_backslash",
    "skip_append_backslash",
    "invert_return_value",
)


def fixed_cases():
    return [
        (b"", 13),
        (b"C:/tmp/", 20),
        (b"C:\\tmp\\", 20),
        (b"C:\\tmp", 20),
        (b"C:\\tmp", 0x400),
        (b"C:\\tmp", 0x401),
        (b"A" * 0x400, 10),
        (b"B" * 0x3FF, 0x3FF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = []
    for _ in range(count):
        kind = rng.choice(("empty", "fwd", "back", "plain", "full"))
        if kind == "empty":
            s = b""
        elif kind == "full":
            s = b"X" * 0x400
        else:
            n = rng.randint(1, 30)
            s = bytes(rng.choice(b"abcXYZ012_") for _ in range(n))
            if kind == "fwd":
                s += b"/"
            elif kind == "back":
                s += b"\\"
        ret = rng.choice((0, 13, 0x3FF, 0x400, 0x405))
        cases.append((s, ret))
    return cases


def model(path_bytes, append_ret, defect=None):
    n = len(path_bytes)
    limit = 0x3FF if defect == "wrong_len_limit_check" else 0x400
    if n == limit:
        return (0, None)
    if n == 0:
        wrote_bs = defect == "append_slash_on_empty"
    else:
        last = path_bytes[-1]
        if last == ord("/"):
            wrote_bs = defect == "append_slash_after_fwd_slash"
        elif last == ord("\\"):
            wrote_bs = defect == "append_slash_after_backslash"
        else:
            wrote_bs = defect != "skip_append_backslash"
    byte_at_n = 0x5C if wrote_bs else 0x00
    ok = 1 if (append_ret & 0xFFFFFFFF) < 0x400 else 0
    if defect == "invert_return_value":
        ok = 1 - ok
    return (ok, (0x400, STR_BLIZZERR, byte_at_n))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4040B0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    buf = machine.alloc(0x500)
    st = {"call": None, "ret": 0, "n": 0}

    def h_append(e):
        assert e.mu.reg_read(UC_X86_REG_EDX) == buf
        byte_at_n = e.read(buf + st["n"], 1)[0]
        st["call"] = (e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDI), byte_at_n)
        return st["ret"]

    machine.hook(FN_APPEND, h_append, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for path_bytes, append_ret in cases:
        st["call"] = None
        st["ret"] = append_ret
        st["n"] = len(path_bytes)
        machine.mu.mem_write(buf, bytes(0x500))
        machine.mu.mem_write(buf, path_bytes + b"\x00")
        eax = machine.call(FUNC, edx=buf, limit=CALL_LIMIT)
        actuals.append((eax & 0xFF, st["call"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    print(f"OK: {len(cases)} cases")
    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
