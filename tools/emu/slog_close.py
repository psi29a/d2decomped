#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0041fd00: Close an SLog handle by flushing, closing its Win32 handle, and unlinking.

    cd tools/emu && .venv/bin/python slog_close.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041fd00
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_EDX, UC_X86_REG_ESI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0041FD00
LOOKUP = 0x0041FA80
FLUSH = 0x0041FA40
UNLINK = 0x0041FC80
IAT_CLOSE_HANDLE = 0x006CC134
CALL_LIMIT = 20000

CLAIMS = (
    "pass_nonzero_second_arg_lookup",
    "skip_null_node_guard",
    "skip_flush_call",
    "wrong_handle_offset",
    "skip_close_handle",
    "skip_unlink_free_call",
)


def model(handle_in, found, bucket_out, win_h_off4, win_h_off8, node_addr, defect=None):
    lookup_flag = 1 if defect == "pass_nonzero_second_arg_lookup" else 0
    events = [("lookup", handle_in, lookup_flag)]
    if not found and defect != "skip_null_node_guard":
        return tuple(events)
    if defect != "skip_flush_call":
        events.append(("flush", node_addr))
    if defect != "skip_close_handle":
        h = win_h_off4 if defect == "wrong_handle_offset" else win_h_off8
        events.append(("close_handle", h))
    if defect != "skip_unlink_free_call":
        events.append(("unlink", bucket_out, node_addr))
    return tuple(events)


def fixed_cases():
    return [
        (0x101, False, 0, 0xAAAA, 0xBBBB),
        (0x202, True, 3, 0x1111, 0x2222),
        (0x303, True, 7, 0x3333, 0x4444),
        (0, False, 1, 0, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.choice((False, True, True)),
            rng.randint(0, 15),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x41FD00)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    node = machine.alloc(0x20)
    record = machine.view("slog_record", node)
    close_stub = 0x00401000
    machine.w32(IAT_CLOSE_HANDLE, close_stub)
    state = {"events": [], "found": False, "bucket": 0}

    def on_lookup(e):
        edi = e.mu.reg_read(UC_X86_REG_EDI)
        out_ptr = e.arg(0)
        flag = e.arg(1)
        state["events"].append(("lookup", edi, flag))
        e.w32(out_ptr, state["bucket"])
        return node if state["found"] else 0

    def on_flush(e):
        state["events"].append(("flush", e.mu.reg_read(UC_X86_REG_ESI)))
        return 0

    def on_close(e):
        state["events"].append(("close_handle", e.arg(0)))
        return 1

    def on_unlink(e):
        state["events"].append((
            "unlink",
            e.mu.reg_read(UC_X86_REG_ESI),
            e.mu.reg_read(UC_X86_REG_EDX),
        ))
        return 0

    machine.hook(LOOKUP, on_lookup, 2)
    machine.hook(FLUSH, on_flush, 0)
    machine.hook(close_stub, on_close, 1)
    machine.hook(UNLINK, on_unlink, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for c in cases:
        handle_in, found, bucket_out, h4, h8 = c
        record.init_flag = h4
        record.file_handle = h8
        state["events"].clear()
        state["found"] = found
        state["bucket"] = bucket_out
        machine.call(FUNC, handle_in, limit=CALL_LIMIT)
        actuals.append(tuple(state["events"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, node)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, node, defect=defect)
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
