#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044aa10: Battle.net MCP 0x11 REQUESTLADDERDATA packet builder and sender.

    cd tools/emu && .venv/bin/python bnet_send_request_ladder_data.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044aa10
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0044AA10
PUBLISH_ARG = 0x00449BF0
MCP_SEND = 0x006BC8A0
G_MCP_CTX = 0x00798FB4
CALL_LIMIT = 20000

CLAIMS = (
    "skip_publish_arg",
    "wrong_opcode",
    "wrong_packet_len",
    "big_endian_rank",
    "wrong_ladder_type",
    "wrong_return_val",
)


def model(ladder_type, start_rank, ctx_val, send_ret, defect=None):
    events = []
    if defect != "skip_publish_arg":
        events.append(("publish", 0))
    op = 0x12 if defect == "wrong_opcode" else 0x11
    lt = ((ladder_type + 1) & 0xFF) if defect == "wrong_ladder_type" else (ladder_type & 0xFF)
    fmt = ">BBH" if defect == "big_endian_rank" else "<BBH"
    payload = struct.pack(fmt, op, lt, start_rank & 0xFFFF)
    plen = 3 if defect == "wrong_packet_len" else 4
    events.append(("send", ctx_val & 0xFFFFFFFF, payload, plen))
    ret = 0 if defect == "wrong_return_val" else (send_ret & 0xFFFFFFFF)
    return (ret, tuple(events))


def fixed_cases():
    return [
        (0x00, 0x0000, 0x11223344, 1),
        (0x03, 0x0102, 0x55667788, 0xABCD),
        (0xFF, 0xFE01, 0x00000001, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.randrange(256),
            rng.getrandbits(16),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x44AA10)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "send_ret": 0}

    def on_publish(e):
        state["events"].append(("publish", e.arg(0)))
        return 0

    def on_send(e):
        ctx = e.arg(0)
        buf = bytes(e.mu.mem_read(e.arg(1), 4))
        plen = e.arg(2)
        state["events"].append(("send", ctx, buf, plen))
        return state["send_ret"]

    machine.hook(PUBLISH_ARG, on_publish, 1)
    machine.hook(MCP_SEND, on_send, 3)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for ladder_type, start_rank, ctx_val, send_ret in cases:
        machine.w32(G_MCP_CTX, ctx_val & 0xFFFFFFFF)
        state["events"].clear()
        state["send_ret"] = send_ret & 0xFFFFFFFF
        eax = machine.call(FUNC, ecx=ladder_type & 0xFF, edx=start_rank & 0xFFFF, limit=CALL_LIMIT)
        actuals.append((eax & 0xFFFFFFFF, tuple(state["events"])))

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
