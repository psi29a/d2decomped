#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00415f10: Adjust SFile archive priority counter (+0x258) under critical section 0x779068.

    cd tools/emu && .venv/bin/python sfile_archive_priority_step.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00415f10
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00415F10
RESOLVE_FN = 0x00415930
CS_ADDR = 0x00779068
IAT_ENTER_CS = 0x006CC218
IAT_LEAVE_CS = 0x006CC214
STUB_ENTER = 0x00401000
STUB_LEAVE = 0x00401010
CALL_LIMIT = 20000

CLAIMS = (
    "skip_enter_cs",
    "skip_leave_cs",
    "wrong_fail_return",
    "invert_flag_delta",
    "skip_priority_update",
    "wrong_success_return",
)


def model(handle, ok, flag, init_prio, defect=None):
    events = []
    if defect != "skip_enter_cs":
        events.append(("enter", CS_ADDR))
    events.append(("resolve", handle & 0xFFFFFFFF))
    if not ok:
        if defect != "skip_leave_cs":
            events.append(("leave", CS_ADDR))
        ret = 1 if defect == "wrong_fail_return" else 0
        return (tuple(events), ret, init_prio & 0xFFFFFFFF)
    delta = 1 if flag == 0 else -1
    if defect == "invert_flag_delta":
        delta = -delta
    elif defect == "skip_priority_update":
        delta = 0
    new_prio = (init_prio + delta) & 0xFFFFFFFF
    if defect != "skip_leave_cs":
        events.append(("leave", CS_ADDR))
    ret = 0 if defect == "wrong_success_return" else 1
    return (tuple(events), ret, new_prio)


def fixed_cases():
    return [
        (0x1001, False, 0, 10),
        (0x1002, False, 1, 20),
        (0x1003, True, 0, 0),
        (0x1004, True, 1, 5),
        (0x1005, True, 7, 0),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.choice([True, True, False]),
            rng.choice([0, 1, rng.randint(2, 100)]),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x415F10)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    archive = machine.alloc(0x280)
    machine.w32(IAT_ENTER_CS, STUB_ENTER)
    machine.w32(IAT_LEAVE_CS, STUB_LEAVE)
    state = {"events": [], "ok": False}

    def on_enter(e):
        state["events"].append(("enter", e.arg(0)))
        return 0

    def on_leave(e):
        state["events"].append(("leave", e.arg(0)))
        return 0

    def on_resolve(e):
        handle = e.mu.reg_read(UC_X86_REG_ECX)
        out_slot = e.mu.reg_read(UC_X86_REG_EAX)
        state["events"].append(("resolve", handle))
        if state["ok"]:
            e.w32(out_slot, archive)
            return 1
        return 0

    machine.hook(STUB_ENTER, on_enter, 1)
    machine.hook(STUB_LEAVE, on_leave, 1)
    machine.hook(RESOLVE_FN, on_resolve, 0)

    cases = gen_cases(args.count, args.seed)
    observed = []
    for handle, ok, flag, init_prio in cases:
        state["events"].clear()
        state["ok"] = ok
        machine.w32(archive + 0x258, init_prio)

        ret = machine.call(FUNC, handle, flag, limit=CALL_LIMIT)
        got = (tuple(state["events"]), ret, machine.r32(archive + 0x258))
        want = model(handle, ok, flag, init_prio)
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
