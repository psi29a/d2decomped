#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00418ec0: Allocate and optionally insert Storm ARCHIVEREC.

    cd tools/emu && .venv/bin/python storm_archive_rec_alloc.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00418ec0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00418EC0
FN_ALLOC = 0x00413020
FN_INSERT = 0x004184B0
STR_TAG = 0x00708398
BASE_SIZE = 0x25C
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_base_size",
    "wrong_tag_ptr",
    "no_or_flag_8",
    "no_zero_links",
    "insert_when_mode_zero",
    "skip_insert_when_mode_nonzero",
)


def model(list_ptr, mode, extra, flags, alloc_ok, rec_buf, defect=None):
    bsz = 0x258 if defect == "wrong_base_size" else BASE_SIZE
    tag = 0 if defect == "wrong_tag_ptr" else STR_TAG
    fl = (flags & 0xFFFFFFFF) if defect == "no_or_flag_8" else ((flags | 8) & 0xFFFFFFFF)
    events = [("alloc", (extra + bsz) & 0xFFFFFFFF, tag, 0xFFFFFFFE, fl)]
    rec = rec_buf if alloc_ok else 0
    links = (0xAAAAAAAA, 0xBBBBBBBB)
    if alloc_ok and defect != "no_zero_links":
        links = (0, 0)
    do_ins = (mode != 0)
    if defect == "insert_when_mode_zero":
        do_ins = True
    elif defect == "skip_insert_when_mode_nonzero":
        do_ins = False
    if do_ins:
        events.append(("insert", list_ptr & 0xFFFFFFFF, rec, mode & 0xFFFFFFFF, 0))
    return (rec, links, tuple(events))


def fixed_cases():
    return [
        (0x1001, 0, 0, 0, True),
        (0x1002, 1, 0x20, 4, True),
        (0x1003, 2, 0x10, 0, False),
        (0x1004, 0, 0x40, 8, False),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.choice([0, 1, 2, 3]),
            rng.randint(0, 0x100),
            rng.getrandbits(16),
            rng.choice([False, True, True]),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x418EC0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    rec_buf = machine.alloc(0x40)
    links = machine.view("sfile_list_link", rec_buf)
    state = {"events": [], "alloc_ret": 0}

    def on_alloc(e):
        state["events"].append(("alloc", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return state["alloc_ret"]

    def on_insert(e):
        state["events"].append((
            "insert",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
        ))
        return 0

    machine.hook(FN_ALLOC, on_alloc, 4)
    machine.hook(FN_INSERT, on_insert, 3)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for list_ptr, mode, extra, flags, alloc_ok in cases:
        state["events"].clear()
        state["alloc_ret"] = rec_buf if alloc_ok else 0
        # Raw canaries; the modeled link fields are read through the view.
        machine.w32(rec_buf, 0xAAAAAAAA)
        machine.w32(rec_buf + 4, 0xBBBBBBBB)
        ret = machine.call(FUNC, mode, extra, flags, ecx=list_ptr, limit=CALL_LIMIT) & 0xFFFFFFFF
        actuals.append((ret, (links.prev, links.next), tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, rec_buf)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, rec_buf, defect=defect)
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
