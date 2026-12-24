#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00443540: Validate character for chat dialog input (alnum, space, ', -, _).

    cd tools/emu && .venv/bin/python chatdlg_char_is_valid.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00443540
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00443540
CALL_LIMIT = 20000

CLAIMS = (
    "reject_space",
    "reject_apostrophe",
    "reject_hyphen",
    "reject_underscore",
    "reject_digits",
    "accept_at_sign",
)


def model(ch, defect=None):
    if defect == "accept_at_sign" and ch == ord("@"):
        return 1
    if ch == ord(" "):
        return 0 if defect == "reject_space" else 1
    if ch == ord("'"):
        return 0 if defect == "reject_apostrophe" else 1
    if ch == ord("-"):
        return 0 if defect == "reject_hyphen" else 1
    if ch == ord("_"):
        return 0 if defect == "reject_underscore" else 1
    if ord("0") <= ch <= ord("9"):
        return 0 if defect == "reject_digits" else 1
    if ord("A") <= ch <= ord("Z") or ord("a") <= ch <= ord("z"):
        return 1
    return 0


def fixed_cases():
    return [
        0x00, 0x1F, ord(" "), ord("!"), ord("'"), ord("-"), ord("/"),
        ord("0"), ord("9"), ord(":"), ord("@"), ord("A"), ord("Z"),
        ord("["), ord("_"), 0x60, ord("a"), ord("z"), ord("{"),
        0x7F, 0x80, 0xFF,
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append(rng.randint(0, 255))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x443540)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ch_buf = machine.alloc(0x10)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for ch in cases:
        machine.mu.mem_write(ch_buf, bytes([ch]))
        ret = machine.call(FUNC, 0, 0, ch_buf, limit=CALL_LIMIT)
        actuals.append(ret)

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(c)
        assert act == exp, f"case {idx} (ch=0x{c:02x}) mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(act != model(c, defect=defect) for c, act in zip(cases, actuals, strict=True))
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
