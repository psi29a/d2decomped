# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00574c60 (pet_list_free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pet_list_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00574c60

FUN_00574c60 (0x00574c60..0x00574cb5, 86 bytes) is pet_list_free: EAX the
owner, one stack argument (ret 4) a pet list whose head is at +0 and count at
+4. It walks the nodes from the head through +0x14; for each node it calls
FUN_00574450 (EDI the owner, ESI the node) and frees the node with
FUN_0040b480(ECX the owner's +0x1c, EDX the node, 0x6e15d8, 0x4a5, 0). Then
it zeroes the list's head and count. The callees are stubbed and recorded.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 8000

FUNC = 0x00574C60
NODE_RELEASE = 0x00574450
FREE = 0x0040B480

CALLS = []
NODES = {}


def on_release(e):
    CALLS.append(("release", e.mu.reg_read(UC_X86_REG_EDI), e.mu.reg_read(UC_X86_REG_ESI)))
    return 0


def on_free(e):
    CALLS.append(("free", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                  e.arg(0), e.arg(1), e.arg(2)))
    return 1


def setup(machine):
    machine.hook(NODE_RELEASE, on_release, 0)
    machine.hook(FREE, on_free, 3)


def run_case(machine, case):
    CALLS.clear()
    owner = machine.alloc(0x20)
    lst = machine.alloc(0x10)
    machine.w32(owner + 0x1C, case["pool"])
    nodes = [machine.alloc(0x20) for _ in case["ids"]]
    for i, node in enumerate(nodes):
        machine.w32(node + 4, case["ids"][i])
        machine.w32(node + 0x14, nodes[i + 1] if i + 1 < len(nodes) else 0)
    machine.w32(lst, nodes[0] if nodes else 0)
    machine.w32(lst + 4, case["count"])
    machine.call(FUNC, lst, limit=LIMIT, require_return=True, regs={"eax": owner})
    run = (owner, nodes, (machine.r32(lst), machine.r32(lst + 4)), list(CALLS))
    case["_run"] = run
    return run[2], run[3]


def model(case, owner, nodes, line=0x4A5, zero=True, release=True):
    calls = []
    for node in nodes:
        if release:
            calls.append(("release", owner, node))
        calls.append(("free", case["pool"], node, 0x6E15D8, line, 0))
    return (0, 0) if zero else None, calls


def predict(case):
    owner, nodes, after, _ = case["_run"]
    tail, calls = model(case, owner, nodes)
    return tail, calls


def mutated_predict(name, case):
    owner, nodes, after, _ = case["_run"]
    if name == "line_4a6":
        tail, calls = model(case, owner, nodes, line=0x4A6)
    elif name == "no_release":
        tail, calls = model(case, owner, nodes, release=False)
    elif name == "count_kept":
        _, calls = model(case, owner, nodes)
        before_head = nodes[0] if nodes else 0
        return (before_head, case["count"]), calls
    elif name == "pool_zero":
        tail, calls = model(dict(case, pool=0), owner, nodes)
    else:
        raise ValueError(name)
    return tail, calls


MUTATIONS = {
    "line_4a6": "free called with line 0x4a6",
    "no_release": "FUN_00574450 not called for each node",
    "count_kept": "the list head and count not zeroed",
    "pool_zero": "the owner's +0x1c pool not passed to the free",
}

FIXED_CASES = [
    {"pool": 0x77, "ids": [], "count": 0},
    {"pool": 0x77, "ids": [], "count": 3},
    {"pool": 0x88, "ids": [1], "count": 1},
    {"pool": 0x99, "ids": [1, 2, 3], "count": 3},
    {"pool": 0, "ids": [5, 6], "count": 2},
    {"pool": 0xFFFFFFFF, "ids": [1, 2, 3, 4, 5, 6], "count": 9},
]


def make_case(rng):
    n = rng.choice([0, 1, 2, 3, 5])
    return {"pool": rng.randrange(1 << 32), "ids": [rng.randrange(100) for _ in range(n)],
            "count": rng.randrange(10)}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=601)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    if not args.exe or not Path(args.exe).is_file():
        raise SystemExit("pass --exe /path/to/Game.exe")
    if sha256(args.exe) != GAME_SHA256:
        raise SystemExit("unexpected Game.exe sha256")

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    machine = emu.Emu(args.exe)
    setup(machine)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        try:
            actual = run_case(machine, case)
        except RuntimeError as err:
            fails.append(f"case {idx}: {err}")
            results.append(None)
            continue
        results.append(actual)
        case["_actual"] = actual
        exp = predict(case)
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, c) != a for c, a in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: pet_list_free ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
