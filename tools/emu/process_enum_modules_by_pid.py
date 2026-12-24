#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00407a20: OpenProcess(0x410, 0, pid), query module via FUN_006b13c2, CloseHandle.

    cd tools/emu && .venv/bin/python process_enum_modules_by_pid.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00407a20
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00407A20
IAT_OPEN_PROCESS = 0x006CC1E8
IAT_CLOSE_HANDLE = 0x006CC134
FN_PSAPI = 0x006B13C2
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_openprocess_access",
    "skip_closehandle_on_null",
    "skip_closehandle_on_ok",
    "invert_enum_result",
    "always_return_zero",
    "swap_buf_and_size_args",
)


def fixed_cases():
    return [
        (100, 0x2000, 0x104, 0, 1),
        (100, 0x2000, 0x104, 0x555, 0),
        (100, 0x2000, 0x104, 0x555, 1),
        (999, 0x3000, 0x200, 0x777, 42),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    return [
        (
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.choice((0, 0x100, rng.randint(1, 0xFFFF))),
            rng.choice((0, 1, 5)),
        )
        for _ in range(count)
    ]


def model(pid, buf, size, h_ret, psapi_ret, defect=None):
    access = 0x400 if defect == "wrong_openprocess_access" else 0x410
    events = [("open", access, 0, pid)]
    if h_ret == 0:
        if defect != "skip_closehandle_on_null":
            events.append(("close", 0))
        return (0, tuple(events))
    if defect == "swap_buf_and_size_args":
        events.append(("psapi", h_ret, 0, size, buf))
    else:
        events.append(("psapi", h_ret, 0, buf, size))
    ok = 1 if psapi_ret != 0 else 0
    if defect == "invert_enum_result":
        ok = 1 - ok
    elif defect == "always_return_zero":
        ok = 0
    if not (defect == "skip_closehandle_on_ok" and psapi_ret != 0):
        events.append(("close", h_ret))
    return (ok, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x407A20)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    events = []
    st = {"h": 0, "ps": 0}

    def h_open(e):
        events.append(("open", e.arg(0), e.arg(1), e.arg(2)))
        return st["h"], 3

    def h_close(e):
        events.append(("close", e.arg(0)))
        return 1, 1

    def h_psapi(e):
        events.append(("psapi", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return st["ps"]

    machine.slots[machine.r32(IAT_OPEN_PROCESS)] = ("OpenProcess", h_open)
    machine.slots[machine.r32(IAT_CLOSE_HANDLE)] = ("CloseHandle", h_close)
    machine.hook(FN_PSAPI, h_psapi, 4)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for pid, buf, size, h_ret, psapi_ret in cases:
        events.clear()
        st["h"] = h_ret
        st["ps"] = psapi_ret
        eax = machine.call(FUNC, size, ecx=pid, edx=buf, limit=CALL_LIMIT)
        actuals.append((eax & 0xFF, tuple(events)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    print(f"OK: {len(cases)} cases")
    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"
        print(f"MUTATION-CHECK OK: {len(CLAIMS)}/{len(CLAIMS)} caught")


if __name__ == "__main__":
    main()
