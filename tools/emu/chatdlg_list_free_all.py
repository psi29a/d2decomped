#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0043f800: Walk linked list at DAT_0077bdb4 via +0x204, free each node, and zero head.

    cd tools/emu && .venv/bin/python chatdlg_list_free_all.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043f800
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0043F800
DAT_HEAD = 0x0077BDB4
MEM_FREE = 0x0040B3C0
FILE_STR = 0x006D5460
NODE_NEXT_OFF = 0x204
NODE_STRIDE = 0x210
CALL_LIMIT = 40000

CLAIMS = (
    "skip_null_head_check",
    "stop_after_one_node",
    "wrong_next_offset",
    "wrong_free_line",
    "wrong_free_file",
    "skip_clear_head",
)


def model(node_addrs, defect=None):
    if not node_addrs and defect != "skip_null_head_check":
        return (0, ())
    if not node_addrs:
        return (0, (("free", 0, FILE_STR, 0x1C01, 0),))
    if defect in ("stop_after_one_node", "wrong_next_offset"):
        seq = node_addrs[:1]
    else:
        seq = node_addrs
    fstr = 0 if defect == "wrong_free_file" else FILE_STR
    line = 0x1C00 if defect == "wrong_free_line" else 0x1C01
    events = tuple(("free", addr, fstr, line, 0) for addr in seq)
    head_after = node_addrs[0] if defect == "skip_clear_head" else 0
    return (head_after, events)


def fixed_cases():
    return [0, 1, 2, 4]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append(rng.randint(0, 6))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x43F800)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pool = machine.alloc(8 * NODE_STRIDE)
    events = []

    def on_free(e):
        node = e.mu.reg_read(UC_X86_REG_ECX)
        events.append((
            "free",
            node,
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
        ))
        # Clobber +0x204 to prove next pointer was loaded before free
        e.w32(node + NODE_NEXT_OFF, 0xDEADBEEF)
        return 0

    machine.hook(MEM_FREE, on_free, 2)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    case_nodes = []
    for n in cases:
        addrs = tuple(pool + i * NODE_STRIDE for i in range(n))
        for i, a in enumerate(addrs):
            machine.w32(a + 0x200, 0)
            machine.w32(a + NODE_NEXT_OFF, addrs[i + 1] if i + 1 < n else 0)
        machine.w32(DAT_HEAD, addrs[0] if addrs else 0)
        events.clear()
        machine.call(FUNC, limit=CALL_LIMIT)
        case_nodes.append(addrs)
        actuals.append((machine.r32(DAT_HEAD), tuple(events)))

    for idx, (addrs, act) in enumerate(zip(case_nodes, actuals, strict=True)):
        exp = model(addrs)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(addrs, defect=defect)
                for addrs, act in zip(case_nodes, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
