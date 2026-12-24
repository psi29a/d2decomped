#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006c4520: Storm SCMD intrusive-list node deleting destructor.

    cd tools/emu && .venv/bin/python scmd_node_deleting_dtor.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c4520
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006C4520
SMEM_FREE = 0x00412650
TAG_DELETE = 0x006CC824
CALL_LIMIT = 20000

CLAIMS = (
    "skip_unlink",
    "wrong_neg_prev",
    "wrong_pos_prev",
    "skip_zero_links",
    "invert_delete_flag",
    "wrong_return_val",
)


def model(linked, neg_prev, flags, defect=None):
    slot_val = 0
    nxt_prev_updated = False
    n0, n4 = (1 if linked else 0), (1 if linked else 0)
    if linked and defect != "skip_unlink":
        if neg_prev:
            slot_val = 0 if defect == "wrong_neg_prev" else 1
        else:
            slot_val = 0 if defect == "wrong_pos_prev" else 1
        nxt_prev_updated = True
        if defect != "skip_zero_links":
            n0, n4 = 0, 0
    want_del = bool(flags & 1)
    if defect == "invert_delete_flag":
        want_del = not want_del
    freed = (("free", TAG_DELETE, 0xFFFFFFFF, 0),) if want_del else ()
    ret_ok = False if defect == "wrong_return_val" else True
    return (slot_val, nxt_prev_updated, n0, n4, freed, ret_ok)


def fixed_cases():
    return [
        (False, False, 0),
        (False, False, 1),
        (True, True, 0),
        (True, True, 1),
        (True, False, 0),
        (True, False, 3),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice([True, False]),
            rng.choice([True, False]),
            rng.randint(0, 7),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x6C4520)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    node = machine.alloc(0x40)
    nxt = machine.alloc(0x40)
    prev_slot = machine.alloc(0x20)
    freed = []

    def on_free(e):
        assert e.arg(0) == node
        freed.append(("free", e.arg(1), e.arg(2), e.arg(3)))
        return 1

    machine.hook(SMEM_FREE, on_free, 4)

    cases = gen_cases(args.count, args.seed)
    observed = []
    for linked, neg_prev, flags in cases:
        freed.clear()
        machine.w32(prev_slot, 0)
        if linked:
            machine.w32(node + 0x00, nxt)
            if neg_prev:
                prv = (~prev_slot) & 0xFFFFFFFF
                machine.w32(node + 0x04, prv)
                machine.w32(nxt + 0x04, 0x11111111)
            else:
                prv = prev_slot
                machine.w32(node + 0x04, prv)
                machine.w32(nxt + 0x04, node)
        else:
            prv = 0
            machine.w32(node + 0x00, 0)
            machine.w32(node + 0x04, 0)
            machine.w32(nxt + 0x04, 0x22222222)

        ret = machine.call(FUNC, flags, ecx=node, limit=CALL_LIMIT)

        got = (
            1 if machine.r32(prev_slot) == nxt else 0,
            machine.r32(nxt + 0x04) == prv if linked else False,
            1 if machine.r32(node + 0x00) != 0 else 0,
            1 if machine.r32(node + 0x04) != 0 else 0,
            tuple(freed),
            ret == node,
        )
        want = model(linked, neg_prev, flags)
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
