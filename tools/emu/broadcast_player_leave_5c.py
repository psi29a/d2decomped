#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052c500: Broadcast SCMD 0x5c for a leaving client's unit to active (state 4) clients.

    cd tools/emu && .venv/bin/python broadcast_player_leave_5c.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052c500
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052C500
CLIENT_UNIT = 0x00537860
GET_ID = 0x00451F50
SEND_5C = 0x0053CA90
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_state_filter",
    "send_to_any_state",
    "skip_get_id",
    "stop_after_first",
    "ignore_null_unit",
    "wrong_client_arg",
)


def model(client, unit, unit_id, nodes, defect=None):
    events = [("unit", 0 if defect == "wrong_client_arg" else client, 0)]
    if unit == 0 and defect != "ignore_null_unit":
        return tuple(events)
    want_state = 3 if defect == "wrong_state_filter" else 4
    for addr, st in nodes:
        if defect == "send_to_any_state" or st == want_state:
            if defect != "skip_get_id":
                events.append(("id", unit))
            events.append(("send", addr, unit_id & 0xFFFFFFFF))
            if defect == "stop_after_first":
                break
    return tuple(events)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52C500)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    game = machine.alloc(0x100)
    pool = machine.alloc(5 * 0x500)
    node_addrs = [pool + i * 0x500 for i in range(5)]
    state = {"events": [], "unit": 0, "uid": 0}

    def on_unit(e):
        state["events"].append(("unit", e.arg(0), e.arg(1)))
        return state["unit"]

    def on_id(e):
        state["events"].append(("id", e.mu.reg_read(UC_X86_REG_ECX)))
        return state["uid"]

    def on_send(e):
        state["events"].append(("send", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    machine.hook(CLIENT_UNIT, on_unit, 2)
    machine.hook(GET_ID, on_id, 0)
    machine.hook(SEND_5C, on_send, 0)

    rng = random.Random(args.seed)
    cases = [
        (0x1111, 0, 0x99, [(node_addrs[0], 4)]),
        (0x2222, 0x5000, 0xAA, []),
        (0x3333, 0x5000, 0xBB, [(node_addrs[0], 4), (node_addrs[1], 3), (node_addrs[2], 4)]),
        (0x4444, 0x6000, 0xCC, [(node_addrs[0], 0), (node_addrs[1], 2)]),
    ]
    for _ in range(args.count):
        n = rng.randint(0, 5)
        nodes = [(node_addrs[i], rng.choice((0, 3, 4, 4, 5))) for i in range(n)]
        unit = 0 if rng.random() < 0.2 else rng.randint(1, 0x7FFFFFFF)
        cases.append((rng.getrandbits(32), unit, rng.getrandbits(32), nodes))

    actuals = []
    for client, unit, uid, nodes in cases:
        machine.w32(game + 0x88, nodes[0][0] if nodes else 0)
        for i, (addr, st) in enumerate(nodes):
            nxt = nodes[i + 1][0] if i + 1 < len(nodes) else 0
            machine.w32(addr + 4, st)
            machine.w32(addr + 0x4A8, nxt)
        state["events"].clear()
        state["unit"] = unit
        state["uid"] = uid
        machine.call(FUNC, ecx=game, edx=client, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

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
