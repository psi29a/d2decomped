#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044a810: Build and send MCP 0x18 CHARUPGRADE packet for character name in ECX.

    cd tools/emu && .venv/bin/python bnet_char_upgrade_send.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044a810
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0044A810
PUBLISH_ARG = 0x00449BF0
STR_COPY = 0x004135D0
STR_LEN = 0x00413750
NET_SEND = 0x006BC8A0
DAT_SOCK = 0x00798FB4
CALL_LIMIT = 20000

CLAIMS = (
    "skip_publish_arg",
    "wrong_opcode",
    "wrong_copy_max",
    "skip_strlen_plus_2",
    "wrong_sock_global",
    "wrong_send_buf_ptr",
)


def model(sock, name_ptr, slen, defect=None):
    events = []
    if defect != "skip_publish_arg":
        events.append(("publish", 0))
    op = 0x17 if defect == "wrong_opcode" else 0x18
    cmax = 0x200 if defect == "wrong_copy_max" else 0x400
    events.append(("copy", name_ptr & 0xFFFFFFFF, cmax, op))
    events.append(("strlen", True))
    s_sock = 0 if defect == "wrong_sock_global" else (sock & 0xFFFFFFFF)
    s_len = (slen & 0xFFFFFFFF) if defect == "skip_strlen_plus_2" else ((slen + 2) & 0xFFFFFFFF)
    buf_ok = False if defect == "wrong_send_buf_ptr" else True
    events.append(("send", s_sock, buf_ok, s_len))
    return tuple(events)


def fixed_cases():
    return [
        (0x1001, 0x2001, 0),
        (0x1002, 0x2002, 7),
        (0x1003, 0x2003, 15),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.randint(0, 0x3FF),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x44A810)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "buf_str": 0, "slen": 0}

    def on_publish(e):
        state["events"].append(("publish", e.arg(0)))
        return 0

    def on_copy(e):
        state["buf_str"] = e.arg(0)
        op = e.read(state["buf_str"] - 1, 1)[0]
        state["events"].append(("copy", e.arg(1), e.arg(2), op))
        return 0

    def on_strlen(e):
        state["events"].append(("strlen", e.arg(0) == state["buf_str"]))
        return state["slen"]

    def on_send(e):
        state["events"].append((
            "send",
            e.arg(0),
            e.arg(1) == state["buf_str"] - 1,
            e.arg(2),
        ))
        return 0

    machine.hook(PUBLISH_ARG, on_publish, 1)
    machine.hook(STR_COPY, on_copy, 3)
    machine.hook(STR_LEN, on_strlen, 1)
    machine.hook(NET_SEND, on_send, 3)

    cases = gen_cases(args.count, args.seed)
    observed = []
    for sock, name_ptr, slen in cases:
        state["events"].clear()
        state["buf_str"] = 0
        state["slen"] = slen
        machine.w32(DAT_SOCK, sock)

        machine.call(FUNC, ecx=name_ptr, limit=CALL_LIMIT)
        got = tuple(state["events"])
        want = model(sock, name_ptr, slen)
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
