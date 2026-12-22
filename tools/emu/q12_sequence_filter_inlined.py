#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0059b4a0: Act 2 Q4->Q5 sequence filter (lookup, IsBadCodePtr check, tail-call).

    cd tools/emu && .venv/bin/python q12_sequence_filter_inlined.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0059b4a0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0059B4A0
FIND_NEXT = 0x00543640
IAT_ISBADCODEPTR = 0x006CC34C
ASSERT_CALLER = 0x00408090
ASSERT_REPORT = 0x00408A60
EXIT_FN = 0x00681E09
ERR_STR = 0x006CC837
STUB_ISBAD = 0x00401000
STUB_TAIL = 0x00401010
CALL_LIMIT = 20000

CLAIMS = (
    "swap_lookup_args",
    "wrong_null_return",
    "skip_bad_code_ptr_assert",
    "wrong_assert_line",
    "wrong_tail_ecx",
    "wrong_tail_ret",
)


def model(f4, f10, found, bad_ptr, tail_ret, defect=None):
    lk = (f10, f4) if defect == "swap_lookup_args" else (f4, f10)
    if not found:
        al = 1 if defect == "wrong_null_return" else 0
        return (lk, False, (), al)
    if bad_ptr and defect != "skip_bad_code_ptr_assert":
        line = 0x34F if defect == "wrong_assert_line" else 0x34E
        return (lk, True, (("assert", line, ERR_STR, 0xFFFFFFFF),), None)
    ecx_ok = False if defect == "wrong_tail_ecx" else True
    ret_al = ((tail_ret ^ 1) & 0xFF) if defect == "wrong_tail_ret" else (tail_ret & 0xFF)
    return (lk, False, (("tail", ecx_ok),), ret_al)


def fixed_cases():
    return [
        (0x1111, 0x2222, False, False, 1),
        (0x3333, 0x4444, True, True, 0),
        (0x5555, 0x6666, True, False, 1),
        (0x7777, 0x8888, True, False, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        f4 = rng.getrandbits(32)
        f10 = rng.getrandbits(32)
        found = rng.choice([True, True, False])
        bad_ptr = rng.choice([True, False, False])
        tret = rng.randint(0, 255)
        cases.append((f4, f10, found, bad_ptr, tret))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x59B4A0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    ctx = machine.alloc(0x100)
    nxt = machine.alloc(0x100)
    machine.w32(ctx + 0xF0, 0x00412345)
    machine.w32(nxt + 0xF0, STUB_TAIL)
    machine.w32(IAT_ISBADCODEPTR, STUB_ISBAD)

    state = {"lk": None, "events": [], "exited": False, "found": False, "bad": False, "tret": 0, "line": 0, "es": 0}

    def on_find(e):
        state["lk"] = (e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX))
        return nxt if state["found"] else 0

    def on_isbad(e):
        assert e.arg(0) == 0x00412345
        return 1 if state["bad"] else 0

    def on_caller(e):
        state["line"] = e.arg(0)
        return 0xBEEF0002

    def on_report(e):
        state["es"] = e.arg(0)
        return 0

    def on_exit(e):
        state["exited"] = True
        state["events"].append(("assert", state["line"], state["es"], e.arg(0)))
        e.mu.emu_stop()
        return 0

    def on_tail(e):
        state["events"].append(("tail", e.mu.reg_read(UC_X86_REG_ECX) == nxt))
        return state["tret"]

    machine.hook(FIND_NEXT, on_find, 0)
    machine.hook(STUB_ISBAD, on_isbad, 1)
    machine.hook(ASSERT_CALLER, on_caller, 0)
    machine.hook(ASSERT_REPORT, on_report, 0)
    machine.hook(EXIT_FN, on_exit, 0)
    machine.hook(STUB_TAIL, on_tail, 0)

    cases = gen_cases(args.count, args.seed)
    observed = []
    for f4, f10, found, bad_ptr, tret in cases:
        state["lk"] = None
        state["events"].clear()
        state["exited"] = False
        state["found"] = found
        state["bad"] = bad_ptr
        state["tret"] = tret
        machine.w32(ctx + 0x04, f4)
        machine.w32(ctx + 0x10, f10)

        ret = machine.call(FUNC, regs={"edi": ctx}, limit=CALL_LIMIT)
        al = None if state["exited"] else (ret & 0xFF)
        got = (state["lk"], state["exited"], tuple(state["events"]), al)
        want = model(f4, f10, found, bad_ptr, tret)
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
