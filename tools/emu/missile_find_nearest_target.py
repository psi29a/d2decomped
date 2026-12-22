#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004c5eb0: Nearest target search wrapper.

    cd tools/emu && .venv/bin/python missile_find_nearest_target.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c5eb0
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EDX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x004C5EB0
SEARCH = 0x004C5C40
CALLBACK = 0x004C5E70
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_default_flags",
    "skip_or_mask",
    "prefer_fallback",
    "skip_out_count",
    "wrong_callback_addr",
    "wrong_exclude_init",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    owner, x, y, radius, flags, excl, has_out, best, fallback, cnt = case
    if flags == 0:
        eff_flags = 0x580 if claim == "wrong_default_flags" else 0x583
    else:
        eff_flags = flags
    if claim != "skip_or_mask":
        eff_flags |= 0xA280
    cb = CALLBACK + 4 if claim == "wrong_callback_addr" else CALLBACK
    init_ctx = (0, 0xFFFFFFFF, 0, excl, 0 if claim == "wrong_exclude_init" else excl, 0)
    event = ("search", owner, x, y, radius, eff_flags, cb, 0, init_ctx)
    if claim == "prefer_fallback":
        ret = fallback if fallback != 0 else best
    else:
        ret = best if best != 0 else fallback
    out_val = 0xDEADBEEF if (not has_out or claim == "skip_out_count") else cnt
    return ret, out_val, [event]


def fixed_cases():
    # (owner, x, y, radius, flags, excl, has_out, best, fallback, cnt)
    return [
        (0x500010, 100, 200, 12, 0, 0x111, True, 0x600010, 0x600020, 3),
        (0x500010, 100, 200, 12, 0x88583, 0x222, True, 0, 0x600030, 5),
        (0x500020, 50, 60, 8, 0x100, 0x333, False, 0x600040, 0, 7),
        (0x500030, 10, 20, 4, 0, 0, True, 0, 0, 0),
        (0x500040, 300, 400, 25, 0x1, 0x999, True, 0x600050, 0x600060, 11),
        (0x500050, 1, 2, 3, 0x40, 0x777, False, 0, 0x600070, 2),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.randrange(0x100000, 0x900000),
            rng.randrange(0, 10000),
            rng.randrange(0, 10000),
            rng.randrange(1, 100),
            rng.choice((0, 0x1, 0x583, 0x88583, rng.randrange(0, 0x100000))),
            rng.randrange(0, 0x100000),
            rng.choice((True, False)),
            rng.choice((0, rng.randrange(0x100000, 0x900000))),
            rng.choice((0, rng.randrange(0x100000, 0x900000))),
            rng.randrange(0, 100),
        ))
    return cases


def verify(machine, state, out_ptr, case, claim=None):
    owner, x, y, radius, flags, excl, has_out, best, fallback, cnt = case
    mu = machine.mu
    mu.mem_write(out_ptr, struct.pack("<I", 0xDEADBEEF))
    state["events"].clear()
    state["fill"] = (best, fallback, cnt)

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    ret = machine.call(
        FUNC,
        y,
        radius,
        flags,
        excl,
        out_ptr if has_out else 0,
        ecx=owner,
        edx=x,
        limit=CALL_LIMIT,
    )

    got_out = struct.unpack("<I", mu.mem_read(out_ptr, 4))[0]
    want_ret, want_out, want_events = simulate(case, claim)
    diffs = []
    if ret != want_ret:
        diffs.append(f"ret={ret:#x} want {want_ret:#x}")
    if got_out != want_out:
        diffs.append(f"out={got_out:#x} want {want_out:#x}")
    if state["events"] != want_events:
        diffs.append(f"events={state['events']} want {want_events}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, out_ptr, cases, claim=None):
    for case in cases:
        verify(machine, state, out_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004c5eb0 (missile_find_nearest_target)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    out_ptr = machine.alloc(0x10)
    state = {"events": [], "fill": (0, 0, 0)}

    def on_search(e):
        ctx_ptr = e.arg(4)
        init_ctx = struct.unpack("<6I", e.mu.mem_read(ctx_ptr, 24))
        state["events"].append((
            "search",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
            e.arg(5),
            init_ctx,
        ))
        best, fallback, cnt = state["fill"]
        e.mu.mem_write(ctx_ptr + 0x00, struct.pack("<I", best))
        e.mu.mem_write(ctx_ptr + 0x08, struct.pack("<I", fallback))
        e.mu.mem_write(ctx_ptr + 0x14, struct.pack("<I", cnt))
        return 0

    machine.hook(SEARCH, on_search, 6)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, out_ptr, cases)
    print(f"FUN_004c5eb0 (missile_find_nearest_target): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, out_ptr, cases, claim=claim)
            except CaseFailure:
                print(f"  mutation {claim}: caught")
            else:
                print(f"  mutation {claim}: ESCAPED")
                escaped.append(claim)
        if escaped:
            raise SystemExit(f"escaped mutations: {', '.join(escaped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
