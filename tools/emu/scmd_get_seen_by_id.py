#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006c4ca0: Search both Storm SCmd parameter lists by id and return node+0x38 (seen flag).

    cd tools/emu && .venv/bin/python scmd_get_seen_by_id.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c4ca0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006C4CA0
LIST0_HEAD = 0x0074C494
LIST1_HEAD = 0x0074C4A0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_second_list",
    "skip_first_list",
    "wrong_value_offset",
    "wrong_id_offset",
    "first_list_priority_reversed",
    "stop_after_first_node",
)


def model(list0, list1, target_id, defect=None):
    lists = [list0, list1]
    if defect == "skip_second_list":
        lists = [list0]
    elif defect == "skip_first_list":
        lists = [list1]
    elif defect == "first_list_priority_reversed":
        lists = [list1, list0]

    for lst in lists:
        for idx, (nid, alt_id, seen, val) in enumerate(lst):
            if defect == "stop_after_first_node" and idx > 0:
                break
            cmp_id = alt_id if defect == "wrong_id_offset" else nid
            if cmp_id == target_id:
                return (val if defect == "wrong_value_offset" else seen) & 0xFFFFFFFF
    return 0


def fixed_cases():
    return [
        ([], [], 1),
        ([(10, 99, 1, 100)], [], 10),
        ([], [(20, 88, 2, 200)], 20),
        ([(10, 99, 1, 100), (20, 88, 3, 300)], [], 20),
        ([(10, 99, 11, 111)], [(10, 99, 22, 222)], 10),
        ([(1, 2, 3, 4)], [(5, 6, 7, 8)], 999),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        n0 = rng.randint(0, 4)
        n1 = rng.randint(0, 4)
        l0 = [(rng.randint(0, 8), rng.randint(0, 8), rng.getrandbits(32), rng.getrandbits(32)) for _ in range(n0)]
        l1 = [(rng.randint(0, 8), rng.randint(0, 8), rng.getrandbits(32), rng.getrandbits(32)) for _ in range(n1)]
        target = rng.randint(0, 9)
        cases.append((l0, l1, target))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6C4CA0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pool = machine.alloc(16 * 0x40)

    def build_list(items, start_slot):
        if not items:
            return 0, start_slot
        head = pool + start_slot * 0x40
        for i, (nid, alt_id, seen, val) in enumerate(items):
            addr = pool + (start_slot + i) * 0x40
            nxt = (pool + (start_slot + i + 1) * 0x40) if i + 1 < len(items) else 0
            machine.w32(addr + 0x04, nxt)
            machine.w32(addr + 0x08, alt_id & 0xFFFFFFFF)
            machine.w32(addr + 0x0C, nid & 0xFFFFFFFF)
            machine.w32(addr + 0x38, seen & 0xFFFFFFFF)
            machine.w32(addr + 0x3C, val & 0xFFFFFFFF)
        return head, start_slot + len(items)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for l0, l1, target in cases:
        h0, nxt_slot = build_list(l0, 0)
        h1, _ = build_list(l1, nxt_slot)
        machine.w32(LIST0_HEAD, h0)
        machine.w32(LIST1_HEAD, h1)
        eax = machine.call(FUNC, target, limit=CALL_LIMIT)
        actuals.append(eax & 0xFFFFFFFF)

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
