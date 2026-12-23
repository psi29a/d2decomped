#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0041fa40: Flush buffered SLog record text via WriteFile and FlushFileBuffers.

    cd tools/emu && .venv/bin/python slog_record_flush.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041fa40
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0041FA40
IAT_WRITE_FILE = 0x006CC1A8
IAT_FLUSH_BUFFERS = 0x006CC328
CALL_LIMIT = 20000

CLAIMS = (
    "skip_zero_len_guard",
    "wrong_buf_offset",
    "use_committed_len",
    "skip_flush_buffers",
    "skip_zero_total_len",
    "skip_zero_committed_len",
)


def fixed_cases():
    return [
        (0x100, 0, 0x22),
        (0x200, 16, 8),
        (0x300, 1, 0),
        (0x400, 0x100, 0x80),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.getrandbits(32),
            rng.choice((0, 1, 16, 64, rng.randint(1, 0x4000))),
            rng.choice((0, 8, rng.randint(1, 0x4000))),
        )
        for _ in range(count)
    ]


def model(hfile, total_len, comm_len, rec_addr, defect=None):
    hf = hfile & 0xFFFFFFFF
    tl = total_len & 0xFFFFFFFF
    cl = comm_len & 0xFFFFFFFF
    if tl == 0 and defect != "skip_zero_len_guard":
        return ((), tl, cl)
    buf_off = 0x18 if defect == "wrong_buf_offset" else 0x1C
    wlen = cl if defect == "use_committed_len" else tl
    events = [("write", hf, (rec_addr + buf_off) & 0xFFFFFFFF, wlen, True, 0)]
    if defect != "skip_flush_buffers":
        events.append(("flush", hf))
    out_tl = tl if defect == "skip_zero_total_len" else 0
    out_cl = cl if defect == "skip_zero_committed_len" else 0
    return (tuple(events), out_tl, out_cl)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x41FA40)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    rec = machine.alloc(0x80)
    record = machine.view("slog_record", rec)
    wf_stub = machine.alloc(0x10)
    fb_stub = machine.alloc(0x10)
    machine.w32(IAT_WRITE_FILE, wf_stub)
    machine.w32(IAT_FLUSH_BUFFERS, fb_stub)

    events = []

    def on_write(e):
        events.append((
            "write",
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3) != 0,
            e.arg(4),
        ))
        return 1

    def on_flush(e):
        events.append(("flush", e.arg(0)))
        return 1

    machine.hook(wf_stub, on_write, 5)
    machine.hook(fb_stub, on_flush, 1)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for hfile, total_len, comm_len in cases:
        record.file_handle = hfile
        record.total_len = total_len
        record.committed_len = comm_len
        events.clear()
        machine.call(FUNC, regs={"esi": rec}, limit=CALL_LIMIT)
        actuals.append((
            tuple(events),
            record.total_len,
            record.committed_len,
        ))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, rec)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, rec, defect=defect)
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
