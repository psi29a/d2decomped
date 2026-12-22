#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0065f390: item property func 24 (use first or draw value, store with param [mod+4]).

    cd tools/emu && .venv/bin/python item_mod_func24_param.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0065f390..0x0065f3e2, 83 bytes, fastcall RET 0x24, 2 callees):
- Returns 0 when mod ([ebp+0xc]) is null.
- Takes val = first ([ebp+0x1c]) when nonzero, else calls
  FUN_0065e9e0(ECX=a0, EDX=[mod+8], [mod+0xc]).
- Calls FUN_0065ea50(ECX=a0, EDX=a7, arg_edx, mod, a2, a3, [mod+4], val, a6)
  and returns its EAX.

# gaps-runs: 0065f390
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
FUNC = 0x0065F390
DRAW_FN = 0x0065E9E0
STORE_FN = 0x0065EA50
CALL_LIMIT = 50000

CLAIMS = (
    "null_mod_calls_store",
    "always_draw",
    "never_draw",
    "zero_param",
    "wrong_param_offset",
    "swap_min_max",
)


class CaseFailure(Exception):
    pass


def simulate(case, mod_ptr, claim=None):
    arg_edx, a0, use_mod, mod_param, mod_min, mod_max, a2, a3, a4, first, a6, a7, a8, draw_ret, store_ret = case
    m = mod_ptr if use_mod else 0
    if m == 0 and claim != "null_mod_calls_store":
        return 0, [], []
    draws = []
    if claim == "always_draw" or (first == 0 and claim != "never_draw"):
        if claim == "swap_min_max":
            draws.append((a0, mod_max, mod_min))
        else:
            draws.append((a0, mod_min, mod_max))
        val = draw_ret
    else:
        val = first
    if claim == "zero_param":
        param = 0
    elif claim == "wrong_param_offset":
        param = mod_min
    else:
        param = mod_param
    stores = [(a0, a7, arg_edx, m, a2, a3, param, val, a6)]
    return store_ret, draws, stores


def fixed_cases():
    return [
        (0x11, 0x20010000, False, 5, 1, 10, 0x22, 0x33, 0x44, 0, 0x66, 0x77, 0x88, 7, 99),
        (0x12, 0x20020000, True, 9, 3, 15, 0x23, 0x34, 0x45, 0, 0x67, 0x78, 0x89, 12, 12),
        (0x13, 0x20030000, True, 4, 2, 20, 0x24, 0x35, 0x46, 17, 0x68, 0x79, 0x8A, 5, 17),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        use_mod = rng.random() > 0.2
        first = 0 if rng.random() < 0.5 else rng.randrange(1, 500)
        cases.append((
            rng.randrange(0, 0x10000),
            rng.randrange(0x1000, 0x7FFF0000),
            use_mod,
            rng.randrange(1, 100),
            rng.randrange(0, 100),
            rng.randrange(100, 500),
            rng.randrange(0, 0x10000),
            rng.randrange(0, 0x10000),
            rng.randrange(0, 0x10000),
            first,
            rng.randrange(0, 0x10000),
            rng.randrange(0, 0x10000),
            rng.randrange(0, 0x10000),
            rng.randrange(0, 500),
            rng.randrange(0, 500),
        ))
    return cases


def verify(machine, state, mod_ptr, case, claim=None):
    arg_edx, a0, use_mod, mod_param, mod_min, mod_max, a2, a3, a4, first, a6, a7, a8, draw_ret, store_ret = case
    mu = machine.mu
    if use_mod:
        mu.mem_write(mod_ptr, struct.pack("<IIII", 0xABCD, mod_param, mod_min, mod_max))
    state["draws"].clear()
    state["stores"].clear()
    state["draw_ret"] = draw_ret
    state["store_ret"] = store_ret

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    m = mod_ptr if use_mod else 0
    got = machine.call(
        FUNC,
        a0, m, a2, a3, a4, first, a6, a7, a8,
        ecx=0xDEAD,
        edx=arg_edx,
        limit=CALL_LIMIT,
    )

    want_ret, want_draws, want_stores = simulate(case, mod_ptr, claim)
    diffs = []
    if got != want_ret:
        diffs.append(f"ret={got:#x} want {want_ret:#x}")
    if state["draws"] != want_draws:
        diffs.append(f"draws={state['draws']} want {want_draws}")
    if state["stores"] != want_stores:
        diffs.append(f"stores={state['stores']} want {want_stores}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, mod_ptr, cases, claim=None):
    for case in cases:
        verify(machine, state, mod_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_0065f390 (item_mod_func24_param)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"draws": [], "stores": [], "draw_ret": 0, "store_ret": 0}

    def on_draw(e):
        state["draws"].append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return state["draw_ret"]

    def on_store(e):
        state["stores"].append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5), e.arg(6),
        ))
        return state["store_ret"]

    machine.hook(DRAW_FN, on_draw, 1)
    machine.hook(STORE_FN, on_store, 7)
    mod_ptr = machine.alloc(0x20)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, mod_ptr, cases)
    print(f"FUN_0065f390 (item_mod_func24_param): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, mod_ptr, cases, claim=claim)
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
