#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005b4a30: Initialize Pandemonium Fortress (level 0x67) and send quest 0x17 state 1 packet.

    cd tools/emu && .venv/bin/python a4q2_init_pandemonium_send_state.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005b4a30
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005B4A30
INIT_LEVEL = 0x0053AEC0
GET_CLIENT = 0x005531C0
SEND_PKT = 0x0053D710
CLIENT_FILE = 0x006E2DA4
CLIENT_LINE = 0x1B8
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_level_id",
    "wrong_client_line",
    "wrong_pkt_opcode",
    "wrong_quest_id",
    "wrong_quest_state",
    "wrong_trailing_bytes",
)


def model(game, player, client_ret, defect=None):
    lvl = 0x66 if defect == "wrong_level_id" else 0x67
    line = 0x1B9 if defect == "wrong_client_line" else CLIENT_LINE
    pkt = bytearray([0x5D, 0x17, 0x01, 0x00, 0x00, 0x00])
    if defect == "wrong_pkt_opcode":
        pkt[0] = 0x5C
    elif defect == "wrong_quest_id":
        pkt[1] = 0x18
    elif defect == "wrong_quest_state":
        pkt[2] = 0x00
    elif defect == "wrong_trailing_bytes":
        pkt[5] = 0xFF
    return (
        (game, player, lvl, 0),
        (player, CLIENT_FILE, line),
        (client_ret, bytes(pkt)),
    )


def fixed_cases():
    return [
        (0x1000, 0x2000, 0x3000),
        (0xAAAAAAAA, 0xBBBBBBBB, 0xCCCCCCCC),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5B4A30)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"client_ret": 0, "c1": None, "c2": None, "c3": None}

    def h_init_level(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["c1"] = (ecx, edx, e.arg(0), e.arg(1))
        return 0

    def h_get_client(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["c2"] = (ecx, edx, e.arg(0))
        return state["client_ret"]

    def h_send_pkt(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["c3"] = (ecx, e.read(edx, 6))
        return 0

    machine.hook(INIT_LEVEL, h_init_level, 2)
    machine.hook(GET_CLIENT, h_get_client, 1)
    machine.hook(SEND_PKT, h_send_pkt, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for game, player, client_ret in cases:
        state["client_ret"] = client_ret
        state["c1"] = None
        state["c2"] = None
        state["c3"] = None
        machine.call(FUNC, ecx=game, regs={"esi": player}, limit=CALL_LIMIT)
        actuals.append((state["c1"], state["c2"], state["c3"]))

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
