#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00555770: Assert non-null game and free warp-tile list at game+0x1b20.

    cd tools/emu && .venv/bin/python warp_tile_list_free.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00555770
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00555770
ASSERT_CALLER = 0x00408090
ASSERT_REPORT = 0x00408A60
EXIT_FN = 0x00681E09
NODE_FREE = 0x00555600
ERR_STR = 0x006CC837
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_assert",
    "wrong_assert_line",
    "skip_free_calls",
    "reverse_free_order",
    "skip_head_zero",
    "wrong_exit_code",
)


def model(is_null, node_ids, defect=None):
    if is_null:
        if defect == "skip_null_assert":
            return (False, (), 0)
        line = 0x12E if defect == "wrong_assert_line" else 0x12D
        code = 0 if defect == "wrong_exit_code" else 0xFFFFFFFF
        return (True, (("assert", line, ERR_STR, code),), None)
    if defect == "skip_free_calls":
        events = ()
    elif defect == "reverse_free_order":
        events = tuple(("free", nid) for nid in reversed(node_ids))
    else:
        events = tuple(("free", nid) for nid in node_ids)
    head_after = (node_ids[0] if node_ids else 0) if defect == "skip_head_zero" else 0
    return (False, events, head_after)


def fixed_cases():
    return [
        (True, ()),
        (False, ()),
        (False, (1,)),
        (False, (1, 2, 3)),
        (False, (4, 1, 5, 2)),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        if rng.randrange(5) == 0:
            cases.append((True, ()))
        else:
            n = rng.randint(0, 5)
            ids = tuple(rng.sample(range(1, 7), n))
            cases.append((False, ids))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x555770)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    game = machine.alloc(0x1C00)
    nodes = {i: machine.alloc(0x100) for i in range(1, 7)}
    addr_to_id = {addr: i for i, addr in nodes.items()}
    state = {"events": [], "exited": False, "line": 0, "err_str": 0}

    def on_caller(e):
        state["line"] = e.arg(0)
        return 0xBEEF0001

    def on_report(e):
        state["err_str"] = e.arg(0)
        assert e.arg(1) == 0xBEEF0001
        assert e.arg(2) == state["line"]
        return 0

    def on_exit(e):
        state["exited"] = True
        state["events"].append(("assert", state["line"], state["err_str"], e.arg(0)))
        e.mu.emu_stop()
        return 0

    def on_free(e):
        c = e.mu.reg_read(UC_X86_REG_ECX)
        d = e.mu.reg_read(UC_X86_REG_EDX)
        assert c == game
        state["events"].append(("free", addr_to_id[d]))
        return 0

    machine.hook(ASSERT_CALLER, on_caller, 0)
    machine.hook(ASSERT_REPORT, on_report, 0)
    machine.hook(EXIT_FN, on_exit, 0)
    machine.hook(NODE_FREE, on_free, 0)

    cases = gen_cases(args.count, args.seed)
    observed = []
    for is_null, node_ids in cases:
        state["events"].clear()
        state["exited"] = False
        state["line"] = 0
        state["err_str"] = 0
        if not is_null:
            for idx, nid in enumerate(node_ids):
                nxt = nodes[node_ids[idx + 1]] if idx + 1 < len(node_ids) else 0
                machine.w32(nodes[nid] + 0xE4, nxt)
            head_ptr = nodes[node_ids[0]] if node_ids else 0
            machine.w32(game + 0x1B20, head_ptr)

        machine.call(FUNC, ecx=0 if is_null else game, limit=CALL_LIMIT)

        head_after = None if is_null else addr_to_id.get(machine.r32(game + 0x1B20), machine.r32(game + 0x1B20))
        got = (state["exited"], tuple(state["events"]), head_after)
        want = model(is_null, node_ids)
        assert got == want, f"mismatch: {got} != {want}"
        observed.append(got)

    print(f"OK: {len(cases)} cases matched FUN_{FUNC:08x}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = any(
                model(*case, defect=claim) != obs
                for case, obs in zip(cases, observed)
            )
            assert caught, f"mutation {claim} was not caught"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
