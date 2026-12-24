#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0050ecb0: Free Glide texture cache.

    cd tools/emu && .venv/bin/python glide_texture_cache_free.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050ecb0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0050ECB0
FN_EVICT = 0x0050EC40
FN_FREE = 0x0040B3C0
STR_FILE = 0x006DD598
LINE_NO = 0x7F
CALL_LIMIT = 20000

CLAIMS = (
    "ignore_evict_flag",
    "evict_only_once",
    "skip_free_slots",
    "wrong_free_line",
    "wrong_free_file",
    "no_zero_header",
)


def model(evict_flag, count_8, slots_1c, cache_ptr, defect=None):
    events = []
    do_evict = (evict_flag != 0) or (defect == "ignore_evict_flag")
    if do_evict and count_8 > 0:
        n = 1 if defect == "evict_only_once" else count_8
        for _ in range(n):
            events.append(("evict", cache_ptr))
    if slots_1c != 0 and defect != "skip_free_slots":
        fno = 0x74 if defect == "wrong_free_line" else LINE_NO
        ffile = 0 if defect == "wrong_free_file" else STR_FILE
        events.append(("free", slots_1c & 0xFFFFFFFF, ffile, fno, 0))
    zeroed = defect != "no_zero_header"
    return (zeroed, tuple(events))


def fixed_cases():
    return [
        (1, 3, 0x10000),
        (0, 3, 0x20000),
        (1, 0, 0x30000),
        (1, 2, 0),
        (0, 0, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice([0, 1, 2]),
            rng.randint(0, 5),
            rng.choice([0, rng.getrandbits(32)]),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x50ECB0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    cache = machine.alloc(0x20)
    cache_view = machine.view("glide_texture_cache", cache)
    state = {"events": []}

    def on_evict(e):
        cptr = e.mu.reg_read(UC_X86_REG_ECX)
        state["events"].append(("evict", cptr))
        view = e.view("glide_texture_cache", cptr)
        view.count = max(0, view.count - 1)
        return 0

    def on_free(e):
        state["events"].append((
            "free",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
        ))
        return 0

    machine.hook(FN_EVICT, on_evict, 0)
    machine.hook(FN_FREE, on_free, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for evict_flag, count_8, slots_1c in cases:
        state["events"].clear()
        for off in range(0, 0x20, 4):
            machine.w32(cache + off, 0xA5A50000 + off)
        cache_view.count = count_8
        cache_view.slots = slots_1c
        machine.call(FUNC, ecx=cache, edx=evict_flag, limit=CALL_LIMIT)
        zeroed = machine.read(cache, 0x20) == bytes(0x20)
        actuals.append((zeroed, tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, cache)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, cache, defect=defect)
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
