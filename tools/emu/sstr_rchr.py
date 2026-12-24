#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004134d0: Storm SStrChrR (last occurrence of byte c; never matches NUL).

    cd tools/emu && .venv/bin/python sstr_rchr.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004134d0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004134D0
SET_ERR = 0x0041C340
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_error_call",
    "wrong_null_error_code",
    "return_first_not_last",
    "match_nul_terminator",
    "ignore_first_byte",
    "use_full_32bit_char",
)


def model(text, ch, defect=None):
    if text is None:
        if defect == "skip_null_error_call":
            return (0, ())
        code = 0x58 if defect == "wrong_null_error_code" else 0x57
        return (0, (("err", code),))
    target = ch if defect == "use_full_32bit_char" else (ch & 0xFF)
    if target == 0:
        if defect == "match_nul_terminator":
            return (len(text), ())
        return (-1, ())
    start = 1 if defect == "ignore_first_byte" else 0
    found = -1
    for i in range(start, len(text)):
        if text[i] == target:
            found = i
            if defect == "return_first_not_last":
                break
    return (found, ())


def fixed_cases():
    return [
        (None, ord("a")),
        (b"", ord("a")),
        (b"abc", 0),
        (b"a/b/c", ord("/")),
        (b"xyz", ord("x")),
        (b"hello", 0x1234006C),
        (b"hello", ord("z")),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    alphabet = b"ab/\01"
    for _ in range(count):
        if rng.random() < 0.12:
            cases.append((None, rng.getrandbits(16)))
        else:
            n = rng.randrange(0, 20)
            raw = bytes(rng.choice(alphabet) for _ in range(n))
            ch = rng.choice((0, rng.choice(alphabet), ord("z"), (rng.getrandbits(24) << 8) | rng.choice(alphabet)))
            cases.append((raw, ch))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4134D0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    buf = machine.alloc(0x80)
    state = {"events": []}

    def on_err(e):
        state["events"].append(("err", e.arg(0)))
        return 0

    machine.hook(SET_ERR, on_err, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for text, ch in cases:
        state["events"].clear()
        if text is None:
            eax = machine.call(FUNC, 0, ch, limit=CALL_LIMIT)
            actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))
        else:
            machine.mu.mem_write(buf, text + b"\x00")
            eax = machine.call(FUNC, buf, ch, limit=CALL_LIMIT) & 0xFFFFFFFF
            rel = -1 if eax == 0 else (eax - buf)
            actuals.append((rel, tuple(state["events"])))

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
