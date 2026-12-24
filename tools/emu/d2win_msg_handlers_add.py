#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00506da0: Add a table of D2Win message handlers to an owner (asserts line 0x4d if null).

    cd tools/emu && .venv/bin/python d2win_msg_handlers_add.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00506da0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00506DA0
ADD_ONE = 0x00506C40
ASSERT_CALLER = 0x00408090
ASSERT_REPORT = 0x00408A60
EXIT_FN = 0x00681E09
ERR_STR = 0x006CC837
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_assert",
    "wrong_assert_line",
    "skip_loop",
    "swap_entry_args",
    "off_by_one_count",
    "reverse_order",
)


def model(is_null, entries, defect=None):
    if is_null:
        if defect == "skip_null_assert":
            return (False, ())
        line = 0x4E if defect == "wrong_assert_line" else 0x4D
        return (True, (("assert", line, ERR_STR, 0xFFFFFFFF),))
    if defect == "skip_loop":
        return (False, ())
    seq = list(entries)
    if defect == "off_by_one_count" and seq:
        seq = seq[:-1]
    elif defect == "reverse_order":
        seq = list(reversed(seq))
    if defect == "swap_entry_args":
        out = tuple(("add", m, fn, prm) for m, prm, fn in seq)
    else:
        out = tuple(("add", m, prm, fn) for m, prm, fn in seq)
    return (False, out)


def fixed_cases():
    return [
        (True, ()),
        (False, ()),
        (False, ((1, 2, 3),)),
        (False, ((0x10, 0x20, 0x30), (0x40, 0x50, 0x60), (0x70, 0x80, 0x90))),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        if rng.randrange(5) == 0:
            cases.append((True, ()))
        else:
            n = rng.randint(0, 6)
            ents = tuple(
                (rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32))
                for _ in range(n)
            )
            cases.append((False, ents))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x506DA0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    owner = machine.alloc(0x40)
    table = machine.alloc(0x100)
    state = {"events": [], "exited": False, "line": 0, "es": 0}

    def on_caller(e):
        state["line"] = e.arg(0)
        return 0xBEEF0003

    def on_report(e):
        state["es"] = e.arg(0)
        return 0

    def on_exit(e):
        state["exited"] = True
        state["events"].append(("assert", state["line"], state["es"], e.arg(0)))
        e.mu.emu_stop()
        return 0

    def on_add(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == owner
        state["events"].append(("add", e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return 0

    machine.hook(ASSERT_CALLER, on_caller, 0)
    machine.hook(ASSERT_REPORT, on_report, 0)
    machine.hook(EXIT_FN, on_exit, 0)
    machine.hook(ADD_ONE, on_add, 2)

    cases = gen_cases(args.count, args.seed)
    observed = []
    for is_null, entries in cases:
        state["events"].clear()
        state["exited"] = False
        for i, (m, prm, fn) in enumerate(entries):
            base = table + i * 12
            machine.w32(base + 0, m)
            machine.w32(base + 4, prm)
            machine.w32(base + 8, fn)

        machine.call(
            FUNC,
            len(entries),
            ecx=0 if is_null else owner,
            edx=table,
            limit=CALL_LIMIT,
        )
        got = (state["exited"], tuple(state["events"]))
        want = model(is_null, entries)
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
