#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004c3b00: S->C 0x9d action 0x17 weapon-switch item packet parser and dispatcher.

    cd tools/emu && .venv/bin/python weapon_switch_item_packet.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c3b00
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004C3B00
PARSE_ITEM = 0x0062E410
APPLY_ITEM = 0x004C3980
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_payload_offset",
    "wrong_len_subtract",
    "wrong_zero_flag",
    "wrong_eax_to_apply",
    "swap_call_order",
    "return_zero_instead_of_apply_ret",
)


def model(pkt_addr, pkt_len_byte, marker, apply_ret, defect=None):
    off = 0x0C if defect == "wrong_payload_offset" else 0x0D
    sub = 0x0C if defect == "wrong_len_subtract" else 0x0D
    zflag = 1 if defect == "wrong_zero_flag" else 0
    eax_arg = 0 if defect == "wrong_eax_to_apply" else pkt_addr
    ev_parse = ("parse", pkt_addr + off, (pkt_len_byte - sub) & 0xFFFFFFFF, zflag)
    ev_apply = ("apply", eax_arg, True, marker & 0xFFFFFFFF)
    events = (ev_apply, ev_parse) if defect == "swap_call_order" else (ev_parse, ev_apply)
    ret = 0 if defect == "return_zero_instead_of_apply_ret" else (apply_ret & 0xFFFFFFFF)
    return (ret, events)


def fixed_cases():
    return [
        (0x0D, 0x11223344, 1),
        (0x20, 0xAABBCCDD, 0),
        (0xFF, 0x55667788, 0x77),
        (0x00, 0xDEADBEEF, 0x42),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((rng.randint(0, 0xFF), rng.getrandbits(32), rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x4C3B00)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    pkt = machine.alloc(0x120)
    state = {"events": [], "out_buf": None, "marker": 0, "apply_ret": 0}

    def on_parse(e):
        out_buf = e.arg(3)
        state["out_buf"] = out_buf
        e.w32(out_buf, state["marker"])
        state["events"].append(("parse", e.arg(0), e.arg(1), e.arg(2)))
        return 1

    def on_apply(e):
        buf_ptr = e.arg(0)
        same_buf = buf_ptr == state["out_buf"]
        val = e.r32(buf_ptr)
        eax = e.mu.reg_read(UC_X86_REG_EAX)
        state["events"].append(("apply", eax, same_buf, val))
        return state["apply_ret"]

    machine.hook(PARSE_ITEM, on_parse, 4)
    machine.hook(APPLY_ITEM, on_apply, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for pkt_len, marker, apply_ret in cases:
        machine.mu.mem_write(pkt + 2, bytes([pkt_len]))
        state["events"].clear()
        state["out_buf"] = None
        state["marker"] = marker
        state["apply_ret"] = apply_ret
        ret = machine.call(FUNC, ecx=pkt, limit=CALL_LIMIT) & 0xFFFFFFFF
        actuals.append((ret, tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(pkt, *c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(pkt, *c, defect=defect)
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
