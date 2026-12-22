#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045e9d0: SCmd portal owner packet handler updating portal names and roster alt IDs.

    cd tools/emu && .venv/bin/python scmd_portal_owner_update.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045e9d0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0045E9D0
UNIT_FIND = 0x00463990
NAME_COPY = 0x004BDFE0
ROSTER_SET = 0x0047A270
UNIT_TYPE_OBJ = 2
SENTINEL = 0xFFFFFFFF
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_unit_type",
    "copy_when_unit1_null",
    "skip_id2_sentinel_check",
    "copy_when_unit2_null",
    "swap_roster_ids",
    "wrong_name_offset",
)


def model(owner_id, id1, id2, u1, u2, name_ptr, defect=None):
    events = []
    utype = 1 if defect == "wrong_unit_type" else UNIT_TYPE_OBJ
    nptr = name_ptr + 1 if defect == "wrong_name_offset" else name_ptr
    events.append(("find", id1, utype))
    if u1 != 0 or defect == "copy_when_unit1_null":
        events.append(("copy", u1, nptr))
    if id2 != SENTINEL or defect == "skip_id2_sentinel_check":
        events.append(("find", id2, utype))
        if u2 != 0 or defect == "copy_when_unit2_null":
            events.append(("copy", u2, nptr))
        a, b = (id2, id1) if defect == "swap_roster_ids" else (id1, id2)
        events.append(("roster", owner_id, a, b))
    return tuple(events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x45E9D0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pkt = machine.alloc(0x40)
    state = {"events": [], "find_rets": []}

    def on_find(e):
        state["events"].append((
            "find",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
        ))
        return state["find_rets"].pop(0)

    def on_copy(e):
        state["events"].append((
            "copy",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
        ))
        return 0

    def on_roster(e):
        state["events"].append((
            "roster",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
        ))
        return 0

    machine.hook(UNIT_FIND, on_find, 0)
    machine.hook(NAME_COPY, on_copy, 0)
    machine.hook(ROSTER_SET, on_roster, 1)

    rng = random.Random(args.seed)
    cases = [
        (0x10, 0x100, SENTINEL, 0, 0),
        (0x10, 0x100, SENTINEL, 0xA000, 0),
        (0x20, 0x100, 0x200, 0, 0),
        (0x20, 0x100, 0x200, 0xA000, 0xB000),
        (0x30, 0x100, 0x200, 0, 0xB000),
    ]
    for _ in range(args.count):
        id2 = rng.choice((SENTINEL, rng.getrandbits(32)))
        u1 = rng.choice((0, rng.getrandbits(32) | 1))
        u2 = rng.choice((0, rng.getrandbits(32) | 1))
        cases.append((rng.getrandbits(32), rng.getrandbits(32), id2, u1, u2))

    actuals = []
    for owner_id, id1, id2, u1, u2 in cases:
        machine.w32(pkt + 1, owner_id)
        machine.w32(pkt + 0x15, id1)
        machine.w32(pkt + 0x19, id2)
        state["events"].clear()
        state["find_rets"] = [u1, u2]
        machine.call(FUNC, ecx=pkt, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, pkt + 5)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, pkt + 5, defect=defect)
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
