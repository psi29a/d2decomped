#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052b8b0: Free all nodes in a D2Net packet queue under its critical section.

    cd tools/emu && .venv/bin/python net_queue_free.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052b8b0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052B8B0
IAT_ENTER_CS = 0x006CC218
IAT_LEAVE_CS = 0x006CC214
MEM_FREE = 0x0040B3C0
STR_D2NET_CPP = 0x006E0488
LINE_NO = 0x5D
OFF_NEXT = 0x20C
MAX_NODES = 6
CALL_LIMIT = 40000

CLAIMS = (
    "skip_enter_cs",
    "skip_leave_cs",
    "stop_after_one_node",
    "wrong_free_line_no",
    "leave_head_nonzero",
    "wrong_return_val",
)


def fixed_cases():
    return [0, 1, 2, 3, 5]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [rng.randint(0, MAX_NODES) for _ in range(count)]


def model(n, cs_addr, nodes, defect=None):
    events = []
    if defect != "skip_enter_cs":
        events.append(("enter", cs_addr))
    limit = min(n, 1) if defect == "stop_after_one_node" else n
    line = (LINE_NO + 1) if defect == "wrong_free_line_no" else LINE_NO
    for i in range(limit):
        events.append(("free", nodes[i], STR_D2NET_CPP, line, 0))
    if defect != "skip_leave_cs":
        events.append(("leave", cs_addr))
    final_head = (nodes[0] if n > 0 else 0) if defect == "leave_head_nonzero" else (nodes[1] if (defect == "stop_after_one_node" and n > 1) else 0)
    ret = 0 if defect == "wrong_return_val" else 1
    return (ret, final_head, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52B8B0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    cs_addr = machine.alloc(0x20)
    head_ptr = machine.alloc(0x10)
    nodes = [machine.alloc(0x220) for _ in range(MAX_NODES)]
    events = []

    def on_enter(e):
        events.append(("enter", e.arg(0)))
        return 0

    def on_leave(e):
        events.append(("leave", e.arg(0)))
        return 0

    def on_free(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        events.append(("free", ecx, edx, e.arg(0), e.arg(1)))
        return 0

    machine.slots[machine.r32(IAT_ENTER_CS)] = ("EnterCriticalSection", lambda e: (on_enter(e), 1))
    machine.slots[machine.r32(IAT_LEAVE_CS)] = ("LeaveCriticalSection", lambda e: (on_leave(e), 1))
    machine.hook(MEM_FREE, on_free, 2)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for n in cases:
        events.clear()
        machine.w32(head_ptr, nodes[0] if n > 0 else 0)
        for i in range(n):
            machine.w32(nodes[i] + OFF_NEXT, nodes[i + 1] if i + 1 < n else 0)
        ret = machine.call(FUNC, ecx=cs_addr, edx=head_ptr, limit=CALL_LIMIT)
        actuals.append((ret, machine.r32(head_ptr), tuple(events)))

    for idx, (n, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(n, cs_addr, nodes)
        assert act == exp, f"case {idx} (n={n}) mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(n, cs_addr, nodes, defect=defect)
                for n, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
