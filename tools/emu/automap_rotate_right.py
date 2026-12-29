# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004578b0 (automap_rotate_right) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python automap_rotate_right.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004578b0

FUN_004578b0 (0x004578b0..0x004578f0, 65 bytes): EDX points at a node pointer (the tree slot).
With node = *EDX, it lifts node's left child (node +0x0c) over node:
node's left link becomes the child's right link (child +0x10), the
child's right link becomes node, and *EDX becomes the child. A null node or a
null left child goes to the assertion path, which these cases do not take.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004578b0
LIMIT = 2000
CHILD = 0x0c
OTHER = 0x10


def run_case(machine, case):
    node = machine.alloc(0x14)
    child = machine.alloc(0x14)
    slot = machine.alloc(4)
    machine.w32(node + 0x0C, case["node_left"])
    machine.w32(node + 0x10, case["node_right"])
    machine.w32(node + CHILD, child)
    machine.w32(child + 0x0C, case["child_left"])
    machine.w32(child + 0x10, case["child_right"])
    machine.w32(slot, node)
    machine.call(FUNC, edx=slot, limit=LIMIT, require_return=True)
    return (machine.r32(slot), machine.r32(node + 0x0C), machine.r32(node + 0x10),
            machine.r32(child + 0x0C), machine.r32(child + 0x10), node, child)


def model(case, swap=False, keep_slot=False, drop_other=False):
    node, child = case["node"], case["child"]
    child_off, other_off = CHILD, OTHER
    if swap:
        child_off, other_off = other_off, child_off
    links = {("n", 0x0C): case["node_left"], ("n", 0x10): case["node_right"],
             ("c", 0x0C): case["child_left"], ("c", 0x10): case["child_right"]}
    moved = links[("c", other_off)]
    links[("n", child_off)] = moved
    if not drop_other:
        links[("c", other_off)] = node
    top = "node" if keep_slot else "child"
    tag = {node: "node", child: "child"}
    cl, cr = links[("c", 0x0C)], links[("c", 0x10)]
    return (top, links[("n", 0x0C)], links[("n", 0x10)], tag.get(cl, cl), tag.get(cr, cr))


def normalize(actual):
    slot, nl, nr, cl, cr, node, child = actual
    tag = {node: "node", child: "child"}
    return (tag.get(slot, slot), nl, nr, tag.get(cl, cl), tag.get(cr, cr))


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "other_rotation":
        return model(case, swap=True)
    if name == "slot_kept":
        return model(case, keep_slot=True)
    if name == "child_link_kept":
        return model(case, drop_other=True)
    raise ValueError(name)


MUTATIONS = {
    "other_rotation": "the opposite child lifted",
    "slot_kept": "the slot not updated to the lifted child",
    "child_link_kept": "the lifted child's link back to the node not written",
}

FIXED_CASES = [
    {"node_left": 0x11110000, "node_right": 0x22220000, "child_left": 0x33330000, "child_right": 0x44440000},
    {"node_left": 0, "node_right": 0, "child_left": 0, "child_right": 0},
    {"node_left": 0xAAAA0000, "node_right": 0xBBBB0000, "child_left": 0xCCCC0000, "child_right": 0xDDDD0000},
]


def make_case(rng):
    return {k: rng.randrange(1 << 32) & ~0xF for k in ("node_left", "node_right", "child_left", "child_right")}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=65)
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
    results = []
    fails = []
    for idx, case in enumerate(cases):
        raw = run_case(machine, case)
        case["node"], case["child"] = raw[5], raw[6]
        actual = normalize(raw)
        results.append(actual)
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
    print(f"PASS: automap_rotate_right ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
