#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005b69f0: Act 4 Tyrael gossip Q30_ActiveFilter.

    cd tools/emu && .venv/bin/python q30_tyrael_gossip_active_filter.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x005b69f0..0x005b6a62, 115 bytes, fastcall RET 0xc, 2 callees):
- Returns 0 if EDX (npc_id) != 0x198.
- Resolves qflags = [player_data(player) + 0x10 + 4 * u8 [[quest+4]+0x6d]].
- Returns 1 if Hellforge (0x1b) bits 0, 1, 0xd are clear; else returns 1
  if Terror's End (0x1a) bits 0xd and 0 are clear; else 0.

# gaps-runs: 005b69f0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005B69F0
PLAYER_DATA = 0x006221A0
CHECK_FLAG = 0x0065C310
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_npc_id",
    "wrong_diff_offset",
    "skip_hellforge_bit1",
    "wrong_hellforge_slot",
    "wrong_diablo_slot",
    "skip_diablo_bit0",
)


class CaseFailure(Exception):
    pass


def simulate(case, qflags_by_diff, claim=None):
    npc_id, player, diff, bits = case
    want_npc = 0x197 if claim == "wrong_npc_id" else 0x198
    if npc_id != want_npc:
        return 0, [], []
    d = (diff + 1) % 3 if claim == "wrong_diff_offset" else diff
    qf = qflags_by_diff[d]
    s_hf = 0x1C if claim == "wrong_hellforge_slot" else 0x1B
    s_db = 0x19 if claim == "wrong_diablo_slot" else 0x1A
    calls = []
    hf_done = False
    hf_bits = (0, 0xD) if claim == "skip_hellforge_bit1" else (0, 1, 0xD)
    for b in hf_bits:
        calls.append((qf, s_hf, b))
        if bits.get((0x1B, b), 0) != 0:
            hf_done = True
            break
    if not hf_done:
        return 1, [player], calls
    calls.append((qf, s_db, 0xD))
    if bits.get((0x1A, 0xD), 0) != 0:
        return 0, [player], calls
    if claim == "skip_diablo_bit0":
        return 1, [player], calls
    calls.append((qf, s_db, 0))
    if bits.get((0x1A, 0), 0) == 0:
        return 1, [player], calls
    return 0, [player], calls


def fixed_cases():
    return [
        (0x197, 0x2001, 0, {}),
        (0x198, 0x2002, 0, {(0x1B, 0): 0, (0x1B, 1): 0, (0x1B, 0xD): 0}),
        (0x198, 0x2003, 1, {(0x1B, 0): 0, (0x1B, 1): 1, (0x1A, 0xD): 0, (0x1A, 0): 1}),
        (0x198, 0x2004, 2, {(0x1B, 0): 1, (0x1A, 0xD): 0, (0x1A, 0): 0}),
        (0x198, 0x2005, 1, {(0x1B, 0): 0, (0x1B, 1): 0, (0x1B, 0xD): 1, (0x1A, 0xD): 1, (0x1A, 0): 0}),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        npc = 0x198 if rng.random() < 0.8 else rng.choice((0, 0x179, 0x197, 0x199))
        bits = {
            (0x1B, 0): rng.choice((0, 1)),
            (0x1B, 1): rng.choice((0, 1)),
            (0x1B, 0xD): rng.choice((0, 1)),
            (0x1A, 0xD): rng.choice((0, 1)),
            (0x1A, 0): rng.choice((0, 1)),
        }
        cases.append((npc, rng.randrange(0x1000, 0x7FFF0000), rng.randrange(0, 3), bits))
    return cases


def verify(machine, state, ptrs, qflags_by_diff, case, claim=None):
    quest_ptr, game_ptr, pdata_ptr = ptrs
    npc_id, player, diff, bits = case
    mu = machine.mu
    machine.view("quest_record", quest_ptr).game = game_ptr
    machine.view("game", game_ptr).difficulty = diff
    pdata = machine.view("player_data", pdata_ptr)
    for i, qf in enumerate(qflags_by_diff):
        setattr(pdata, f"quest_flags_{i}", qf)

    state["pd_calls"].clear()
    state["flag_calls"].clear()
    state["bits"] = bits

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    got = machine.call(FUNC, player, 0x11, 0x22, ecx=quest_ptr, edx=npc_id, limit=CALL_LIMIT) & 0xFF

    want_ret, want_pd, want_flags = simulate(case, qflags_by_diff, claim)
    diffs = []
    if got != want_ret:
        diffs.append(f"ret={got} want {want_ret}")
    if state["pd_calls"] != want_pd:
        diffs.append(f"pd={state['pd_calls']} want {want_pd}")
    if state["flag_calls"] != want_flags:
        diffs.append(f"flags={state['flag_calls']} want {want_flags}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, ptrs, qflags_by_diff, cases, claim=None):
    for case in cases:
        verify(machine, state, ptrs, qflags_by_diff, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_005b69f0 (q30_tyrael_gossip_active_filter)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    ptrs = (machine.alloc(0x40), machine.alloc(0x80), machine.alloc(0x40))
    qflags_by_diff = (0x30010000, 0x30020000, 0x30030000)
    state = {"pd_calls": [], "flag_calls": [], "bits": {}}

    def on_pd(e):
        state["pd_calls"].append(e.arg(0))
        return ptrs[2]

    def on_flag(e):
        qf, slot, bit = e.arg(0), e.arg(1), e.arg(2)
        state["flag_calls"].append((qf, slot, bit))
        return state["bits"].get((slot, bit), 0)

    machine.hook(PLAYER_DATA, on_pd, 1)
    machine.hook(CHECK_FLAG, on_flag, 3)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, ptrs, qflags_by_diff, cases)
    print(f"FUN_005b69f0 (q30_tyrael_gossip_active_filter): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, ptrs, qflags_by_diff, cases, claim=claim)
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
