#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00592880: Send Act 1 Q4 Cain S->C 0x5D quest-state packet (quest 0x04, alert 0x01).

    cd tools/emu && .venv/bin/python quest_a1_cain_send_state_pkt.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00592880
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00592880
GET_CLIENT = 0x005531C0
SEND_PKT = 0x0053D710
SRC_FILE = 0x006E1C48
SRC_LINE = 0x265
CALL_LIMIT = 5000

CLAIMS = (
    "wrong_source_line",
    "wrong_source_file",
    "wrong_pkt_opcode",
    "wrong_quest_id",
    "wrong_alert_byte",
    "zero_return_value",
)


def model(unit, client_ret, send_ret, defect=None):
    line = SRC_LINE - 1 if defect == "wrong_source_line" else SRC_LINE
    sfile = 0 if defect == "wrong_source_file" else SRC_FILE
    op = 0x5E if defect == "wrong_pkt_opcode" else 0x5D
    qid = 0x03 if defect == "wrong_quest_id" else 0x04
    alert = 0x02 if defect == "wrong_alert_byte" else 0x01
    pkt = bytes((op, qid, alert, 0, 0, 0))
    ret = 0 if defect == "zero_return_value" else (send_ret & 0xFFFFFFFF)
    return (ret, (("client", unit, sfile, line), ("send", client_ret, pkt)))


def fixed_cases():
    return [
        (0x1000, 0x2000, 1),
        (0x3000, 0x4000, 0xAA),
        (0, 0x5000, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = list(fixed_cases())
    for _ in range(count):
        out.append((rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x592880)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "client_ret": 0, "send_ret": 0}

    def on_client(e):
        state["events"].append((
            "client",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
        ))
        return state["client_ret"]

    def on_send(e):
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        pkt = bytes(e.mu.mem_read(edx, 6))
        state["events"].append(("send", e.mu.reg_read(UC_X86_REG_ECX), pkt))
        return state["send_ret"]

    machine.hook(GET_CLIENT, on_client, 1)
    machine.hook(SEND_PKT, on_send, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for unit, client_ret, send_ret in cases:
        state["events"].clear()
        state["client_ret"] = client_ret
        state["send_ret"] = send_ret
        eax = machine.call(FUNC, ecx=unit, limit=CALL_LIMIT)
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
