#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0041c0f0: Append a 12-byte Storm message-table entry to global list 0x7790e8.

    cd tools/emu && .venv/bin/python storm_msg_table_register.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041c0f0
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0041C0F0
G_HEAD = 0x007790E8
IAT_GET_HEAP = 0x006CC31C
IAT_HEAP_ALLOC = 0x006CC318
STUB_GET_HEAP = 0x00401000
STUB_HEAP_ALLOC = 0x00401008
CREATE_DATA = 0x0041BEF0
CALL_LIMIT = 20000

CLAIMS = (
    "prepend_instead_of_append",
    "wrong_alloc_size",
    "wrong_alloc_flags",
    "wrong_id_mask",
    "skip_val_store",
    "nonzero_next",
)


def model(existing_ids, new_id, data_val, defect=None):
    eff_id = (new_id & 0xFF) if defect == "wrong_id_mask" else (new_id & 0xFFFF)
    eff_val = 0 if defect == "skip_val_store" else data_val
    alloc_flags = 8 if defect == "wrong_alloc_flags" else 4
    alloc_size = 0x10 if defect == "wrong_alloc_size" else 0x0C
    next_ptr = 1 if defect == "nonzero_next" else 0
    entry = (eff_id, eff_val, next_ptr)
    if defect == "prepend_instead_of_append":
        chain = [entry] + [(x, 0xAAAA, 0) for x in existing_ids]
    else:
        chain = [(x, 0xAAAA, 0) for x in existing_ids] + [entry]
    return tuple(chain), (0x5555, alloc_flags, alloc_size)


def fixed_cases():
    return [
        ((), 0x1234, 0xDEAD0001),
        ((0x0010,), 0x5678, 0xDEAD0002),
        ((0x0010, 0x0020), 0xABCD, 0xDEAD0003),
        ((0x0001, 0x0002, 0x0003), 0xFF01, 0xDEAD0004),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        n = rng.randint(0, 4)
        existing = tuple(rng.randint(1, 0xFFFF) for _ in range(n))
        new_id = rng.randint(0, 0xFFFFFFFF)
        data_val = rng.randint(1, 0xFFFFFFFF)
        cases.append((existing, new_id, data_val))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x41C0F0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pre_nodes = [machine.alloc(0x10) for _ in range(6)]
    new_node = machine.alloc(0x10)
    state = {"data_val": 0, "alloc_args": None}

    machine.w32(IAT_GET_HEAP, STUB_GET_HEAP)
    machine.w32(IAT_HEAP_ALLOC, STUB_HEAP_ALLOC)

    def hook_get_heap(_e):
        return 0x5555

    def hook_heap_alloc(e):
        state["alloc_args"] = (e.arg(0), e.arg(1), e.arg(2))
        machine.w32(new_node + 0x00, 0xFFFFFFFF)
        machine.w32(new_node + 0x04, 0xFFFFFFFF)
        machine.w32(new_node + 0x08, 0xFFFFFFFF)
        return new_node

    def hook_create_data(_e):
        return state["data_val"]

    machine.hook(STUB_GET_HEAP, hook_get_heap, 0)
    machine.hook(STUB_HEAP_ALLOC, hook_heap_alloc, 3)
    machine.hook(CREATE_DATA, hook_create_data, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for existing, new_id, data_val in cases:
        state["data_val"] = data_val
        state["alloc_args"] = None
        if not existing:
            machine.w32(G_HEAD, 0)
        else:
            machine.w32(G_HEAD, pre_nodes[0])
            for i, eid in enumerate(existing):
                machine.w32(pre_nodes[i] + 0x00, eid & 0xFFFF)
                machine.w32(pre_nodes[i] + 0x04, 0xAAAA)
                nxt = pre_nodes[i + 1] if i + 1 < len(existing) else 0
                machine.w32(pre_nodes[i] + 0x08, nxt)
        machine.call(FUNC, new_id, limit=CALL_LIMIT)
        chain = []
        cur = machine.r32(G_HEAD)
        seen = 0
        while cur != 0 and seen < 10:
            nxt = machine.r32(cur + 0x08)
            chain.append((machine.r16(cur), machine.r32(cur + 4), 0 if nxt == 0 or seen < len(existing) else 1))
            cur = nxt
            seen += 1
        actuals.append((tuple(chain), state["alloc_args"]))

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
