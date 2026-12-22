#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0050f1b0: Release one Glide subtile slot to the pool free list.

    cd tools/emu && .venv/bin/python glide_subtile_slot_release.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0050f1b0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0050F1B0
FIND_SLOT = 0x0050EFE0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_count_zero_guard",
    "skip_owner_clear",
    "wrong_owner_offset",
    "skip_head_tail_empty",
    "skip_tail_link",
    "skip_count_dec",
)


def model(count, head, tail, found, has_owner, owner_w4, arg, defect=None):
    if count == 0 and defect != "skip_count_zero_guard":
        return ((), count, head, tail, owner_w4, 1 if has_owner else 0, 0, 0)
    calls = (("find", arg),)
    if not found:
        new_cnt = count if defect == "skip_count_dec" else (count - 1) & 0xFFFFFFFF
        return (calls, new_cnt, head, tail, owner_w4, 1 if has_owner else 0, 0, 0)
    new_w4 = owner_w4
    new_n8 = 1 if has_owner else 0
    if has_owner and defect != "skip_owner_clear":
        if defect == "wrong_owner_offset":
            new_w4 = owner_w4
        else:
            new_w4 = 0
        new_n8 = 0
    new_cnt = count if defect == "skip_count_dec" else (count - 1) & 0xFFFFFFFF
    tail_next = 0
    node_prev = 0
    if head == 0:
        if defect == "skip_head_tail_empty":
            new_head, new_tail = head, tail
        else:
            new_head, new_tail = 1, 1
    else:
        new_head = head
        if defect == "skip_tail_link":
            new_tail = tail
        else:
            tail_next = 1
            node_prev = 2
            new_tail = 1
    return (calls, new_cnt, new_head, new_tail, new_w4, new_n8, tail_next, node_prev)


def fixed_cases():
    return [
        (0, 0, 0, True, True, 0x1234, 0x11),
        (3, 0, 0, False, False, 0x5555, 0x22),
        (2, 0, 0, True, True, 0xABCD, 0x33),
        (5, 0, 0, True, False, 0x7777, 0x44),
        (4, 2, 2, True, True, 0xBEEF, 0x55),
        (1, 2, 2, True, False, 0x0042, 0x66),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cnt = rng.choice([0, 1, 2, rng.randint(3, 50)])
        non_empty = rng.choice([0, 2])
        found = rng.choice([True, False])
        has_owner = rng.choice([True, False])
        w4 = rng.randint(1, 0xFFFF)
        arg = rng.getrandbits(32)
        cases.append((cnt, non_empty, non_empty, found, has_owner, w4, arg))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x50F1B0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pool = machine.alloc(0x40)
    node = machine.alloc(0x40)
    old_tail = machine.alloc(0x40)
    owner = machine.alloc(0x40)
    state = {"calls": [], "ret_node": 0}

    def on_find(e):
        a = e.mu.reg_read(UC_X86_REG_EAX)
        d = e.mu.reg_read(UC_X86_REG_EDX)
        assert d == pool
        state["calls"].append(("find", a))
        return state["ret_node"]

    machine.hook(FIND_SLOT, on_find, 0)

    def ptr_tag(p):
        if p == 0:
            return 0
        if p == node:
            return 1
        if p == old_tail:
            return 2
        return p

    cases = gen_cases(args.count, args.seed)
    observed = []
    for cnt, head_t, tail_t, found, has_owner, w4, arg in cases:
        state["calls"].clear()
        state["ret_node"] = node if found else 0
        machine.w32(pool + 0x08, cnt)
        machine.w32(pool + 0x14, old_tail if head_t == 2 else 0)
        machine.w32(pool + 0x18, old_tail if tail_t == 2 else 0)
        machine.w32(old_tail + 0x0C, 0)
        machine.w32(node + 0x08, owner if has_owner else 0)
        machine.w32(node + 0x10, 0)
        machine.w32(owner + 0x04, w4 & 0xFFFF)

        machine.call(FUNC, ecx=pool, edx=arg, limit=CALL_LIMIT)

        got = (
            tuple(state["calls"]),
            machine.r32(pool + 0x08),
            ptr_tag(machine.r32(pool + 0x14)),
            ptr_tag(machine.r32(pool + 0x18)),
            machine.r16(owner + 0x04),
            1 if machine.r32(node + 0x08) == owner else 0,
            ptr_tag(machine.r32(old_tail + 0x0C)),
            ptr_tag(machine.r32(node + 0x10)),
        )
        want = model(cnt, head_t, tail_t, found, has_owner, w4, arg)
        assert got == want, f"mismatch: {got} != {want}"
        observed.append(got)

    print(f"OK: {len(cases)} cases matched FUN_{FUNC:08x}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*case, defect=claim) != obs
                for case, obs in zip(cases, observed)
            )
            assert caught, f"mutation {claim} was not caught"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
