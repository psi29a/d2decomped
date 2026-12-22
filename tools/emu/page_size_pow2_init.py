#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00411a20: Compute smallest power-of-two >= SYSTEM_INFO.dwPageSize and store in DAT_00776cb8.

    cd tools/emu && .venv/bin/python page_size_pow2_init.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00411a20
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00411A20
IAT_GET_SYSTEM_INFO = 0x006CC1F0
DAT_PAGE_POW2 = 0x00776CB8
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_field_offset",
    "no_min_one",
    "strict_gt_loop",
    "linear_step",
    "skip_global_store",
    "return_raw_page_size",
)


def model(field0, page_size, init_global, defect=None):
    src = field0 if defect == "wrong_field_offset" else page_size
    if defect == "no_min_one" and src == 0:
        val = 0
    elif defect == "return_raw_page_size":
        val = src & 0xFFFFFFFF
    else:
        val = 1
        if src > 1:
            if defect == "linear_step":
                val = src & 0xFFFFFFFF
            elif defect == "strict_gt_loop":
                while val <= src and val < 0x80000000:
                    val = (val * 2) & 0xFFFFFFFF
                if val == src:
                    val = (val * 2) & 0xFFFFFFFF
            else:
                while val < src:
                    val = (val * 2) & 0xFFFFFFFF
    stored = init_global if defect == "skip_global_store" else val
    return (val & 0xFFFFFFFF, stored & 0xFFFFFFFF)


def fixed_cases():
    return [
        (0x1111, 0, 0xDEADBEEF),
        (0x2222, 1, 0xDEADBEEF),
        (0x3333, 2, 0xDEADBEEF),
        (0x4444, 3, 0xDEADBEEF),
        (0x5555, 4, 0xDEADBEEF),
        (0x6666, 5, 0xDEADBEEF),
        (0x7777, 4096, 0xDEADBEEF),
        (0x8888, 4097, 0xDEADBEEF),
        (0x9999, 65536, 0xDEADBEEF),
        (0xAAAA, 0x80000000, 0xDEADBEEF),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        exp = rng.randint(0, 31)
        base = 1 << exp
        ps = rng.choice((0, 1, base, max(0, base - 1), min(0x80000000, base + 1)))
        cases.append((rng.getrandbits(32), ps, rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x411A20)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"field0": 0, "page_size": 0}

    def h_get_system_info(e):
        ptr = e.arg(0)
        e.mu.mem_write(ptr, b"\x00" * 0x24)
        e.w32(ptr, state["field0"])
        e.w32(ptr + 4, state["page_size"])
        return (0, 1)

    iat_slot = machine.r32(IAT_GET_SYSTEM_INFO)
    machine.slots[iat_slot] = ("GetSystemInfo", h_get_system_info)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for field0, page_size, init_global in cases:
        state["field0"] = field0
        state["page_size"] = page_size
        machine.w32(DAT_PAGE_POW2, init_global)
        eax = machine.call(FUNC, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, machine.r32(DAT_PAGE_POW2)))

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
