#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00451220: Scalar deleting destructor for TSExportTableSync<SGAMEDATA,...>.

    cd tools/emu && .venv/bin/python sgamedata_export_table_sync_dtor.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00451220
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00451220
IAT_DEL_CS = 0x006CC1FC
BASE_DTOR = 0x00450760
FREE_FN = 0x00412650
TAG_DELETE = 0x006CC824
CALL_LIMIT = 5000

CLAIMS = (
    "wrong_cs_offset",
    "skip_base_dtor",
    "wrong_flag_mask",
    "invert_flag_check",
    "skip_null_this_check",
    "wrong_free_tag",
)


def model(this_ptr, flags, defect=None):
    cs_off = 0x4C if defect == "wrong_cs_offset" else 0x50
    events = [("del_cs", (this_ptr + cs_off) & 0xFFFFFFFF)]
    if defect != "skip_base_dtor":
        events.append(("base_dtor", this_ptr))
    mask = 2 if defect == "wrong_flag_mask" else 1
    flag_set = ((flags & mask) == 0) if defect == "invert_flag_check" else ((flags & mask) != 0)
    non_null = True if defect == "skip_null_this_check" else (this_ptr != 0)
    if flag_set and non_null:
        tag = 0 if defect == "wrong_free_tag" else TAG_DELETE
        events.append(("free", this_ptr, tag, 0xFFFFFFFF, 0))
    return (this_ptr & 0xFFFFFFFF, tuple(events))


def fixed_cases():
    return [
        (0x10000, 0),
        (0x10000, 1),
        (0x10000, 2),
        (0x10000, 3),
        (0, 1),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        tp = 0 if rng.choice((True, False, False)) else (rng.getrandbits(32) & ~0xF) | 0x1000
        out.append((tp, rng.choice((0, 1, 2, 3, 0xFE, 0xFF, rng.getrandbits(32)))))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x451220)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": []}

    def on_del_cs(e):
        state["events"].append(("del_cs", e.arg(0)))
        return 0

    def on_base_dtor(e):
        state["events"].append(("base_dtor", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_free(e):
        state["events"].append(("free", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    slot = emu.STUB + 16 * (len(machine.slots) + 1)
    machine.slots[slot] = ("DeleteCriticalSection", lambda e: (on_del_cs(e), 1))
    machine.w32(IAT_DEL_CS, slot)
    machine.hook(BASE_DTOR, on_base_dtor, 0)
    machine.hook(FREE_FN, on_free, 4)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for this_ptr, flags in cases:
        state["events"].clear()
        eax = machine.call(FUNC, flags, ecx=this_ptr, limit=CALL_LIMIT)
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
