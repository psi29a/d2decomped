#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004c5fa0: Predicate testing whether skill target is owner's pet with PetType flag 0x08.

    cd tools/emu && .venv/bin/python skill_target_is_own_pet_flag8.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c5fa0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004C5FA0
TARGET_CHECKED = 0x004648F0
PET_OWNER = 0x00479150
PET_TYPE_OF = 0x00479180
G_DATA_TABLES = 0x00744304
PET_STRIDE = 0xE0
NUM_PETS = 4
FLAG_MASK = 0x08
CALL_LIMIT = 20000

CLAIMS = (
    "skip_monster_type_check",
    "skip_owner_match",
    "wrong_null_owner_id",
    "off_by_one_pet_bound",
    "wrong_flag_mask",
    "invert_result",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def model(has_owner, owner_id, has_target, target_type, target_id, pet_owner_ret, pet_type_ret, row_flag, defect=None):
    events = [("target", has_owner)]
    if not has_target:
        return (0, tuple(events))
    if defect != "skip_monster_type_check" and target_type != 1:
        return (0, tuple(events))
    events.append(("pet_owner", target_id))
    expected_oid = (0 if defect == "wrong_null_owner_id" else 0xFFFFFFFF) if not has_owner else owner_id
    if defect != "skip_owner_match" and pet_owner_ret != expected_oid:
        return (0, tuple(events))
    events.append(("pet_type", target_id))
    pt = s32(pet_type_ret)
    pt_ok = (0 <= pt <= NUM_PETS) if defect == "off_by_one_pet_bound" else (0 <= pt < NUM_PETS)
    if not pt_ok:
        return (0, tuple(events))
    mask = 0x04 if defect == "wrong_flag_mask" else FLAG_MASK
    res = 1 if (row_flag & mask) != 0 else 0
    if defect == "invert_result":
        res ^= 1
    return (res, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4C5FA0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    tables = machine.alloc(0xC80)
    pets = machine.alloc(NUM_PETS * PET_STRIDE)
    owner = machine.alloc(0x40)
    target = machine.alloc(0x40)
    machine.w32(G_DATA_TABLES, tables)
    machine.w32(tables + 0xBE8, pets)
    machine.w32(tables + 0xBF0, NUM_PETS)

    state = {"events": [], "has_target": True, "pet_owner_ret": 0, "pet_type_ret": 0}

    def on_target(e):
        state["events"].append(("target", e.mu.reg_read(UC_X86_REG_ECX) == owner))
        return target if state["has_target"] else 0

    def on_pet_owner(e):
        state["events"].append(("pet_owner", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["pet_owner_ret"]

    def on_pet_type(e):
        state["events"].append(("pet_type", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["pet_type_ret"]

    machine.hook(TARGET_CHECKED, on_target, 0)
    machine.hook(PET_OWNER, on_pet_owner, 0)
    machine.hook(PET_TYPE_OF, on_pet_type, 0)

    rng = random.Random(args.seed)
    cases = [
        (True, 0x10, False, 1, 0x20, 0x10, 0, 0x08),
        (True, 0x10, True, 0, 0x20, 0x10, 0, 0x08),
        (True, 0x10, True, 1, 0x20, 0x99, 0, 0x08),
        (False, 0, True, 1, 0x20, 0xFFFFFFFF, 1, 0x08),
        (True, 0x10, True, 1, 0x20, 0x10, 0xFFFFFFFF, 0x08),
        (True, 0x10, True, 1, 0x20, 0x10, NUM_PETS, 0x08),
        (True, 0x10, True, 1, 0x20, 0x10, 2, 0x04),
        (True, 0x10, True, 1, 0x20, 0x10, 2, 0x08),
    ]
    for _ in range(args.count):
        ho = rng.choice((False, True, True))
        oid = rng.getrandbits(32)
        po = (0xFFFFFFFF if not ho else oid) if rng.choice((True, True, False)) else rng.getrandbits(32)
        pt = rng.choice((0xFFFFFFFF, 0, 1, 2, 3, NUM_PETS))
        cases.append((
            ho,
            oid,
            rng.choice((False, True, True, True)),
            rng.choice((0, 1, 1, 2)),
            rng.getrandbits(32),
            po,
            pt,
            rng.choice((0x00, 0x04, 0x08, 0x0C, 0xFF)),
        ))

    actuals = []
    for c in cases:
        ho, oid, ht, ttype, tid, po, pt, rflag = c
        machine.w32(owner + 0xC, oid)
        machine.w32(target, ttype)
        machine.w32(target + 0xC, tid)
        if 0 <= s32(pt) < NUM_PETS:
            machine.mu.mem_write(pets + s32(pt) * PET_STRIDE + 4, bytes([rflag]))
        state["events"].clear()
        state["has_target"] = ht
        state["pet_owner_ret"] = po
        state["pet_type_ret"] = pt
        eax = machine.call(FUNC, 0, ecx=(owner if ho else 0), limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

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
