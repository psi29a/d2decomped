#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00408000: Strip cached source-root prefix from ErrorManager.cpp file paths.

    cd tools/emu && .venv/bin/python error_source_path_strip.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00408000
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00408000
STRLEN_FN = 0x00413750
G_PREFIX_LEN = 0x0074F0D4
STR_A = 0x006CD068
STR_B = 0x006CD04C
CALL_LIMIT = 20000

CLAIMS = (
    "no_clamp_negative",
    "swap_init_strings",
    "reinit_when_nonzero",
    "strip_when_equal",
    "always_return_path",
    "always_add_skip",
)


def model(init_cache, len_a, len_b, path_ptr, path_len, defect=None):
    cache = init_cache
    do_init = (cache == 0) or (defect == "reinit_when_nonzero")
    if do_init:
        diff = (len_b - len_a) if defect == "swap_init_strings" else (len_a - len_b)
        if diff < 0 and defect != "no_clamp_negative":
            cache = 0
        else:
            cache = diff & 0xFFFFFFFF
    if defect == "always_return_path":
        ret = path_ptr
    elif defect == "always_add_skip":
        ret = (path_ptr + cache) & 0xFFFFFFFF
    else:
        cmp_ok = (path_len >= cache) if defect == "strip_when_equal" else (path_len > cache)
        ret = ((path_ptr + cache) & 0xFFFFFFFF) if cmp_ok else path_ptr
    return ret, cache


def fixed_cases():
    return [
        (0, 22, 24, 0x10000, 30),
        (0, 30, 20, 0x10000, 15),
        (0, 30, 20, 0x10000, 10),
        (0, 30, 20, 0x10000, 5),
        (8, 30, 20, 0x20000, 12),
        (8, 30, 20, 0x20000, 8),
        (8, 30, 20, 0x20000, 4),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        init_cache = rng.choice((0, 0, 5, 10, 20))
        len_a = rng.randint(10, 40)
        len_b = rng.randint(10, 40)
        path_ptr = rng.randint(0x1000, 0x7FFF0000)
        path_len = rng.randint(0, 40)
        cases.append((init_cache, len_a, len_b, path_ptr, path_len))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x408000)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"lens": {}}

    def hook_strlen(e):
        return state["lens"][e.arg(0)]

    machine.hook(STRLEN_FN, hook_strlen, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for init_cache, len_a, len_b, path_ptr, path_len in cases:
        machine.w32(G_PREFIX_LEN, init_cache)
        state["lens"] = {STR_A: len_a, STR_B: len_b, path_ptr: path_len}
        ret = machine.call(FUNC, ecx=path_ptr, limit=CALL_LIMIT)
        actuals.append((ret, machine.r32(G_PREFIX_LEN)))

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
