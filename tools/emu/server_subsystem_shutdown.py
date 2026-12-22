#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052c030: Shut down server subsystem locks/state, clear globals, and return 1.

    cd tools/emu && .venv/bin/python server_subsystem_shutdown.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052c030
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0052C030
LOCKS_DELETE = 0x00537730
IAT_DELETE_CS = 0x006CC1FC
STUB_DELETE_CS = 0x00401000
CS_ADDR = 0x00882D18
CLEANUP_2 = 0x00537120
DAT_38 = 0x00883D38
DAT_44 = 0x00883D44
DAT_WORD = 0x00731000
CALL_LIMIT = 20000

CLAIMS = (
    "swap_first_two_calls",
    "wrong_cs_addr",
    "skip_third_call",
    "skip_zero_883d38",
    "skip_zero_883d44",
    "wrong_word_731000",
    "wrong_return_val",
)


def model(v38, v44, vword_hi, defect=None):
    cs = 0x00882D14 if defect == "wrong_cs_addr" else CS_ADDR
    c1 = ("locks_delete",)
    c2 = ("delete_cs", cs)
    events = [c2, c1] if defect == "swap_first_two_calls" else [c1, c2]
    if defect != "skip_third_call":
        events.append(("cleanup_2",))
    out38 = (v38 & 0xFFFFFFFF) if defect == "skip_zero_883d38" else 0
    out44 = (v44 & 0xFFFFFFFF) if defect == "skip_zero_883d44" else 0
    lo_word = 0 if defect == "wrong_word_731000" else 1
    out_word_dw = ((vword_hi & 0xFFFF) << 16) | lo_word
    ret = 0 if defect == "wrong_return_val" else 1
    return (ret, out38, out44, out_word_dw, tuple(events))


def fixed_cases():
    return [
        (0x11111111, 0x22222222, 0xABCD),
        (0xFFFFFFFF, 0x00000001, 0x0000),
        (0, 0x87654321, 0x5555),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(16),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x52C030)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    events = []

    machine.w32(IAT_DELETE_CS, STUB_DELETE_CS)
    machine.hook(LOCKS_DELETE, lambda _e: (events.append(("locks_delete",)), 0)[1], 0)
    machine.hook(STUB_DELETE_CS, lambda e: (events.append(("delete_cs", e.arg(0))), 0)[1], 1)
    machine.hook(CLEANUP_2, lambda _e: (events.append(("cleanup_2",)), 0)[1], 0)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for v38, v44, vword_hi in cases:
        machine.w32(DAT_38, v38)
        machine.w32(DAT_44, v44)
        machine.w32(DAT_WORD, ((vword_hi & 0xFFFF) << 16) | 0xBEEF)
        events.clear()
        ret = machine.call(FUNC, limit=CALL_LIMIT) & 0xFFFFFFFF
        actuals.append((
            ret,
            machine.r32(DAT_38),
            machine.r32(DAT_44),
            machine.r32(DAT_WORD),
            tuple(events),
        ))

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
