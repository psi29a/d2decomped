#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00401090: Scalar deleting destructor for vtable 0x006ff984 object.

    cd tools/emu && .venv/bin/python sparse_fields_808_scalar_dtor.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00401090
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00401090
VTABLE = 0x006FF984
FREE_MEMBER = 0x00681FDC
DELETE_SELF = 0x004053F0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_vtable_write",
    "skip_free_member",
    "skip_zero_member",
    "skip_delete_self",
    "delete_on_wrong_flag_bit",
    "return_zero_instead_of_this",
)


def model(obj_addr, init_vtable, member_ptr, flags, defect=None):
    events = []
    vtable = init_vtable if defect == "skip_vtable_write" else VTABLE
    new_member = member_ptr
    if member_ptr != 0:
        if defect != "skip_free_member":
            events.append(("free", member_ptr))
        if defect != "skip_zero_member":
            new_member = 0
    bit = 2 if defect == "delete_on_wrong_flag_bit" else 1
    if (flags & bit) != 0 and defect != "skip_delete_self":
        events.append(("delete", obj_addr))
    ret = 0 if defect == "return_zero_instead_of_this" else obj_addr
    return (ret, vtable, new_member, tuple(events))


def fixed_cases():
    return [
        (0x11111111, 0, 0),
        (0x22222222, 0, 1),
        (0x33333333, 0x00AA1000, 0),
        (0x44444444, 0x00BB2000, 1),
        (0x55555555, 0x00CC3000, 2),
        (0x66666666, 0, 3),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        init_vt = rng.getrandbits(32)
        member = 0 if rng.choice((True, False)) else rng.randint(1, 0x7FFFFFFF)
        flags = rng.choice((0, 1, 2, 3, 0xFF, rng.getrandbits(32)))
        cases.append((init_vt, member, flags))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x401090)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    obj = machine.alloc(0x20)
    obj_view = machine.view("sparse_fields_808", obj)
    events = []

    def on_free(e):
        events.append(("free", e.arg(0)))
        return 0

    def on_delete(e):
        events.append(("delete", e.arg(0)))
        return 0

    machine.hook(FREE_MEMBER, on_free, 0)
    machine.hook(DELETE_SELF, on_delete, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for init_vt, member, flags in cases:
        obj_view.vtable = init_vt
        obj_view.member = member
        events.clear()
        eax = machine.call(FUNC, flags, ecx=obj, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, obj_view.vtable, obj_view.member, tuple(events)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(obj, *c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(obj, *c, defect=defect)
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
