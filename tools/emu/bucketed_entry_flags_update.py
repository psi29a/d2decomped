#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005b1c00: Set or clear flag mask at [node+4] after bucketed_entry_node_find.

    cd tools/emu && .venv/bin/python bucketed_entry_flags_update.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005b1c00
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005B1C00
BUCKETED_ENTRY_NODE_FIND = 0x005B1BC0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_table_guard",
    "skip_null_entry_guard",
    "reject_kind_1",
    "allow_kind_2",
    "invert_enable_bitop",
    "zero_instead_of_and_not",
)


def model(has_table, has_entry, kind, found, init_flags, mask, enable, entry_addr, table_addr, defect=None):
    t = table_addr if has_table else 0
    ent = entry_addr if has_entry else 0
    if not has_table and defect != "skip_null_table_guard":
        return (init_flags & 0xFFFFFFFF, ())
    if not has_entry and defect != "skip_null_entry_guard":
        return (init_flags & 0xFFFFFFFF, ())
    if has_entry:
        if defect == "reject_kind_1":
            valid = kind == 0
        elif defect == "allow_kind_2":
            valid = kind in (0, 1, 2)
        else:
            valid = kind in (0, 1)
        if not valid:
            return (init_flags & 0xFFFFFFFF, ())

    events = (("find", ent, t),)
    if not found:
        return (init_flags & 0xFFFFFFFF, events)

    do_set = (enable == 0) if defect == "invert_enable_bitop" else (enable != 0)
    if do_set:
        out = (init_flags | mask) & 0xFFFFFFFF
    elif defect == "zero_instead_of_and_not":
        out = 0
    else:
        out = (init_flags & (~mask & 0xFFFFFFFF)) & 0xFFFFFFFF
    return (out, events)


def fixed_cases():
    return [
        (False, True, 0, True, 0xFF00, 0x000F, 1),
        (True, False, 0, True, 0xFF00, 0x000F, 1),
        (True, True, 2, True, 0xFF00, 0x000F, 1),
        (True, True, 0, False, 0xFF00, 0x000F, 1),
        (True, True, 1, True, 0x0F0F, 0x00F0, 1),
        (True, True, 0, True, 0xFFFF, 0x00FF, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.choice((False, True, True, True)),
            rng.choice((False, True, True, True)),
            rng.choice((0, 1, 2, 3)),
            rng.choice((False, True, True)),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice((0, 1, 2)),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5B1C00)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    table = machine.alloc(0x40)
    entry = machine.alloc(0x40)
    node = machine.alloc(0x40)
    state = {"events": [], "ret": 0}

    def h_find(e):
        state["events"].append((
            "find",
            e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
        ))
        return state["ret"]

    machine.hook(BUCKETED_ENTRY_NODE_FIND, h_find, 0)
    entry_view = machine.view("bucketed_entry", entry)
    node_view = machine.view("bucketed_entry_node", node)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for has_table, has_entry, kind, found, init_flags, mask, enable in cases:
        entry_view.kind = kind
        node_view.flags = init_flags
        state["events"].clear()
        state["ret"] = node if found else 0
        machine.call(
            FUNC,
            mask,
            enable,
            ecx=table if has_table else 0,
            edx=entry if has_entry else 0,
            limit=CALL_LIMIT,
        )
        actuals.append((node_view.flags, tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, entry, table)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, entry, table, defect=defect)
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
