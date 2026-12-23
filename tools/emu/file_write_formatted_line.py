#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045b960: Format a variadic line with wvsprintfA and write it with WriteFile.

    cd tools/emu && .venv/bin/python file_write_formatted_line.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0045b960
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0045B960
IAT_WVSPRINTFA = 0x006CC4AC
IAT_WRITEFILE = 0x006CC1A8
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_va_list_args",
    "wrong_write_handle",
    "wrong_write_len",
    "wrong_written_init",
    "nonzero_overlapped",
    "wrong_return_val",
)


def fixed_cases():
    return [
        (0x100, 0x11, 0x22, b"hello\n", 1),
        (0x200, 0x1234, 0x5678, b"val=42\r\n", 0),
        (0x300, 0, 0xFFFFFFFF, b"", 1),
        (0x400, 0xAA, 0xBB, b"0123456789abcdef", 1),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        h = rng.getrandbits(32)
        a0 = rng.getrandbits(32)
        a1 = rng.getrandbits(32)
        n = rng.randint(0, 64)
        payload = bytes(rng.randint(32, 126) for _ in range(n))
        wf_ret = rng.randint(0, 1)
        out.append((h, a0, a1, payload, wf_ret))
    return out


def model(handle, va0, va1, payload, wf_ret, fmt_addr, defect=None):
    va_pair = (va1 & 0xFFFFFFFF, va0 & 0xFFFFFFFF) if defect == "wrong_va_list_args" else (va0 & 0xFFFFFFFF, va1 & 0xFFFFFFFF)
    w_handle = ((handle + 1) & 0xFFFFFFFF) if defect == "wrong_write_handle" else (handle & 0xFFFFFFFF)
    w_len = (len(payload) + 1) if defect == "wrong_write_len" else len(payload)
    w_init = 0 if defect == "wrong_written_init" else len(payload)
    ovl = 1 if defect == "nonzero_overlapped" else 0
    ret = (wf_ret ^ 1) if defect == "wrong_return_val" else wf_ret
    return (
        ret,
        ("wvsprintfA", fmt_addr, va_pair),
        ("WriteFile", w_handle, payload, w_len, w_init, ovl),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x45B960)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    fmt_addr = machine.alloc(0x20)
    machine.mu.mem_write(fmt_addr, b"%d %d\x00")
    state = {"payload": b"", "wf_ret": 0, "ev_fmt": None, "ev_wf": None}

    def on_wvsprintf(e):
        buf = e.arg(0)
        fmt = e.arg(1)
        va = e.arg(2)
        p = state["payload"]
        e.mu.mem_write(buf, p + b"\x00")
        state["ev_fmt"] = ("wvsprintfA", fmt, (e.r32(va), e.r32(va + 4)))
        return len(p)

    def on_writefile(e):
        h = e.arg(0)
        buf = e.arg(1)
        nbytes = e.arg(2)
        pwritten = e.arg(3)
        ovl = e.arg(4)
        init_written = e.r32(pwritten)
        data = e.read(buf, nbytes)
        state["ev_wf"] = ("WriteFile", h, data, nbytes, init_written, ovl)
        return state["wf_ret"]

    machine.slots[machine.r32(IAT_WVSPRINTFA)] = ("wvsprintfA", lambda e: (on_wvsprintf(e), 3))
    machine.slots[machine.r32(IAT_WRITEFILE)] = ("WriteFile", lambda e: (on_writefile(e), 5))

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for handle, va0, va1, payload, wf_ret in cases:
        state["payload"] = payload
        state["wf_ret"] = wf_ret
        state["ev_fmt"] = None
        state["ev_wf"] = None
        ret = machine.call(FUNC, handle, fmt_addr, va0, va1, cdecl=True, limit=CALL_LIMIT)
        actuals.append((ret, state["ev_fmt"], state["ev_wf"]))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, fmt_addr)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, fmt_addr, defect=defect)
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
