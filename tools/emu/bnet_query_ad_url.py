#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0051abb0: Send Battle.net SID_QUERYADURL (0x41) packet and return URL pointer.

    cd tools/emu && .venv/bin/python bnet_query_ad_url.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0051abb0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0051ABB0
PKT_BEGIN = 0x00520C00
PKT_SEND = 0x0051C5C0
PKT_END = 0x00520B70
G_AD_RESP = 0x008818DC
PKT_ID = 0x41
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_packet_id",
    "wrong_payload_size",
    "treat_zero_as_error",
    "call_finish_on_error",
    "null_response_adds_four",
    "omit_plus_four",
)


def s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


def fixed_cases():
    return [
        (0x11223344, 0, 0x10000000),
        (0x55667788, 1, 0x20000000),
        (0x99AABBCC, 0, 0),
        (0xDDEEFF00, 0xFFFFFFFF, 0x30000000),
        (0x00000001, 0x80000000, 0x40000000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.getrandbits(32),
            rng.choice((0, 1, 0x7FFFFFFF, 0xFFFFFFFF, 0x80000000)),
            rng.choice((0, 0x12340000, rng.getrandbits(32))),
        )
        for _ in range(count)
    ]


def model(ad_id, send_ret, resp_ptr, defect=None):
    pid = 0x40 if defect == "wrong_packet_id" else PKT_ID
    psz = 8 if defect == "wrong_payload_size" else 4
    events = [("begin", pid), ("send", pid, ad_id & 0xFFFFFFFF, psz)]
    sr = s32(send_ret)
    failed = (sr <= 0) if defect == "treat_zero_as_error" else (sr < 0)
    if failed:
        if defect == "call_finish_on_error":
            events.append(("end", pid))
        return (0, tuple(events))
    events.append(("end", pid))
    p = resp_ptr & 0xFFFFFFFF
    if p == 0:
        ret = 4 if defect == "null_response_adds_four" else 0
    else:
        ret = p if defect == "omit_plus_four" else ((p + 4) & 0xFFFFFFFF)
    return (ret, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x51ABB0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "send_ret": 0}

    def on_begin(e):
        state["events"].append(("begin", e.mu.reg_read(UC_X86_REG_ECX) & 0xFF))
        return 0

    def on_send(e):
        cl = e.mu.reg_read(UC_X86_REG_ECX) & 0xFF
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        payload = e.r32(edx)
        state["events"].append(("send", cl, payload, e.arg(0)))
        return state["send_ret"]

    def on_end(e):
        state["events"].append(("end", e.mu.reg_read(UC_X86_REG_ECX) & 0xFF))
        return 0

    machine.hook(PKT_BEGIN, on_begin, 0)
    machine.hook(PKT_SEND, on_send, 1)
    machine.hook(PKT_END, on_end, 0)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for ad_id, send_ret, resp_ptr in cases:
        machine.w32(G_AD_RESP, resp_ptr)
        state["events"].clear()
        state["send_ret"] = send_ret
        eax = machine.call(FUNC, ecx=ad_id, limit=CALL_LIMIT)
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
