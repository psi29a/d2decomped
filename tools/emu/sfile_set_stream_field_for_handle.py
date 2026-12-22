#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0041a8f0: Update field +0x1c on all SFile stream nodes matching a file handle.

    cd tools/emu && .venv/bin/python sfile_set_stream_field_for_handle.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041a8f0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0041A8F0
IAT_ENTER_CS = 0x006CC218
IAT_LEAVE_CS = 0x006CC214
SFILE_LOCK = 0x00779068
STREAM_LIST_HEAD = 0x00708368
MAX_NODES = 5
CALL_LIMIT = 40000

CLAIMS = (
    "lock_on_null_handle",
    "skip_lock",
    "update_non_matching_nodes",
    "stop_after_first_match",
    "wrong_field_offset",
    "ignore_negative_head",
)


def fixed_cases():
    return [
        (0, 0x999, "pos", [(0x100, 1), (0x200, 2)]),
        (0x100, 0x777, "neg", [(0x100, 1)]),
        (0x100, 0x555, "zero", []),
        (0x100, 0xABC, "pos", [(0x100, 1), (0x200, 2), (0x100, 3)]),
        (0x300, 0xDEF, "pos", [(0x100, 1), (0x200, 2)]),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        handle = rng.choice([0, 0x100, 0x200, 0x300])
        val = rng.getrandbits(32)
        hmode = rng.choice(["pos", "pos", "pos", "zero", "neg"])
        n = rng.randint(1, MAX_NODES) if hmode == "pos" else 0
        items = [(rng.choice([0x100, 0x200, 0x300]), rng.getrandbits(32)) for _ in range(n)]
        out.append((handle, val, hmode, items))
    return out


def model(handle, val, hmode, items, defect=None):
    if handle == 0:
        locks = (("enter", SFILE_LOCK), ("leave", SFILE_LOCK)) if defect == "lock_on_null_handle" else ()
        return (locks, tuple(v for _, v in items))
    locks = () if defect == "skip_lock" else (("enter", SFILE_LOCK), ("leave", SFILE_LOCK))
    if hmode == "zero" or (hmode == "neg" and defect != "ignore_negative_head"):
        return (locks, tuple(v for _, v in items))
    out = []
    matched = False
    for h, orig in items:
        hit = True if defect == "update_non_matching_nodes" else (h == handle)
        if hit and not (defect == "stop_after_first_match" and matched):
            matched = True
            out.append(orig if defect == "wrong_field_offset" else (val & 0xFFFFFFFF))
        else:
            out.append(orig)
    return (locks, tuple(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x41A8F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    nodes = [machine.alloc(0x40) for _ in range(MAX_NODES)]
    locks = []

    def on_enter(e):
        locks.append(("enter", e.arg(0)))
        return 0

    def on_leave(e):
        locks.append(("leave", e.arg(0)))
        return 0

    machine.slots[machine.r32(IAT_ENTER_CS)] = ("EnterCriticalSection", lambda e: (on_enter(e), 1))
    machine.slots[machine.r32(IAT_LEAVE_CS)] = ("LeaveCriticalSection", lambda e: (on_leave(e), 1))

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for handle, val, hmode, items in cases:
        locks.clear()
        for i, (h, orig) in enumerate(items):
            machine.w32(nodes[i] + 0x04, nodes[i + 1] if i + 1 < len(items) else 0x80000001)
            machine.w32(nodes[i] + 0x1C, orig)
            machine.w32(nodes[i] + 0x24, h)
        if hmode == "pos" and items:
            machine.w32(STREAM_LIST_HEAD, nodes[0])
        elif hmode == "neg":
            machine.w32(STREAM_LIST_HEAD, 0x80000001)
        else:
            machine.w32(STREAM_LIST_HEAD, 0)
        machine.call(FUNC, regs={"esi": handle, "edi": val}, limit=CALL_LIMIT)
        actuals.append((tuple(locks), tuple(machine.r32(nodes[i] + 0x1C) for i in range(len(items)))))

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
