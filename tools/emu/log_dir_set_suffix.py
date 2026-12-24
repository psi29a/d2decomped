#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0040f5a0: Set global log directory path DAT_00708018 with suffix.

    cd tools/emu && .venv/bin/python log_dir_set_suffix.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040f5a0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0040F5A0
FN_GAMELOGS_PATH = 0x0040F000
FN_SNPRINTF = 0x00413A40
DAT_LOG_DIR = 0x00708018
STR_FMT = 0x006CE200
MAX_PATH = 0x104
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_gamelogs_len",
    "wrong_dest_addr",
    "wrong_fmt_len",
    "wrong_fmt_ptr",
    "swap_prefix_suffix",
    "skip_format_call",
)


def model(prefix, suffix, defect=None):
    gl_len = 0x100 if defect == "wrong_gamelogs_len" else MAX_PATH
    events = [("gamelogs_path", gl_len)]
    if defect != "skip_format_call":
        dst = DAT_LOG_DIR + 4 if defect == "wrong_dest_addr" else DAT_LOG_DIR
        flen = 0x100 if defect == "wrong_fmt_len" else MAX_PATH
        fmt = 0 if defect == "wrong_fmt_ptr" else STR_FMT
        a, b = (suffix, prefix) if defect == "swap_prefix_suffix" else (prefix, suffix)
        events.append(("snprintf", dst, flen, fmt, a, b))
    return tuple(events)


def fixed_cases():
    return [
        (b"C:\\D2\\Logs\\", b"D2"),
        (b"logs/", b"game.log"),
        (b"", b"suffix"),
        (b"prefix", b""),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    alpha = b"abcdefghijklmnopqrstuvwxyz0123456789_\\"
    for _ in range(count):
        p = bytes(rng.choice(alpha) for _ in range(rng.randint(1, 20)))
        s = bytes(rng.choice(alpha) for _ in range(rng.randint(1, 12)))
        cases.append((p, s))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x40F5A0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    suffix_buf = machine.alloc(0x80)
    state = {"events": [], "prefix": b""}

    def on_gamelogs_path(e):
        buf = e.mu.reg_read(UC_X86_REG_ECX)
        buflen = e.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("gamelogs_path", buflen))
        e.mu.mem_write(buf, state["prefix"] + b"\x00")
        return 0

    def on_snprintf(e):
        dst = e.arg(0)
        flen = e.arg(1)
        fmt = e.arg(2)
        p_str = e.cstr(e.arg(3)).encode("latin1")
        s_str = e.cstr(e.arg(4)).encode("latin1")
        state["events"].append(("snprintf", dst, flen, fmt, p_str, s_str))
        return 0

    machine.hook(FN_GAMELOGS_PATH, on_gamelogs_path, 0)
    machine.hook(FN_SNPRINTF, on_snprintf, 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for prefix, suffix in cases:
        state["events"].clear()
        state["prefix"] = prefix
        machine.mu.mem_write(suffix_buf, suffix + b"\x00")
        machine.call(FUNC, ecx=suffix_buf, limit=CALL_LIMIT)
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
