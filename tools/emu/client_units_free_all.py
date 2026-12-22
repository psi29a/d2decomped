#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004659c0: walk both client unit hash tables and free each node via FUN_00465870.

    cd tools/emu && .venv/bin/python client_units_free_all.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x004659c0..0x00465a94, 213 bytes, plain RET, 1 callee):
- No arguments. Walks the 6 unit types in the fixed .rdata order at
  0x006d6abc..0x006d6ad3: (1, 0, 2, 3, 4, 5).
- Pass 1 walks the 6 x 128-bucket hash table at 0x007a5e70; pass 2 walks the
  6 x 128-bucket hash table at 0x007a5270.
- For each non-null bucket head ESI, reads next = *(uint32_t*)(ESI + 0xe4),
  calls FUN_00465870 (receiving the unit in ESI, plain RET), and writes next
  back to the bucket head before advancing ESI = next until null.

# gaps-runs: 004659c0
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
FUNC = 0x004659C0
CALLEE = 0x00465870
TBL1 = 0x007A5E70
TBL2 = 0x007A5270
TYPE_ORDER = (1, 0, 2, 3, 4, 5)
BUCKETS = 0x80
NEXT_OFF = 0xE4
NODE_STRIDE = 0xF0
CALL_LIMIT = 500000

CLAIMS = (
    "swap_pass_order",
    "linear_type_order",
    "skip_pass2",
    "skip_chain_tail",
    "leave_head_nonzero",
    "wrong_bucket_count",
)


class CaseFailure(Exception):
    pass


def simulate(entries1, entries2, claim=None):
    order = (0, 1, 2, 3, 4, 5) if claim == "linear_type_order" else TYPE_ORDER
    passes = [(entries2, TBL2), (entries1, TBL1)] if claim == "swap_pass_order" else [(entries1, TBL1), (entries2, TBL2)]
    if claim == "skip_pass2":
        passes = [passes[0]]
    max_b = (BUCKETS - 1) if claim == "wrong_bucket_count" else BUCKETS
    want_calls = []
    for table_map, _ in passes:
        for utype in order:
            for bucket in range(max_b):
                chain = table_map.get((utype, bucket), ())
                if claim == "skip_chain_tail" and len(chain) > 1:
                    chain = chain[:1]
                want_calls.extend(chain)
    want_cleared = claim != "leave_head_nonzero"
    return want_calls, want_cleared


def fixed_cases(pool_base):
    def node(i):
        return pool_base + i * NODE_STRIDE

    return [
        ({}, {}),
        (
            {(1, 0): [node(0), node(1)], (0, 5): [node(2)], (5, 127): [node(3)]},
            {(1, 3): [node(4)], (2, 127): [node(5), node(6)]},
        ),
        (
            {(0, 0): [node(0)], (1, 0): [node(1)]},
            {(4, 10): [node(2), node(3), node(4)]},
        ),
    ]


def build_cases(pool_base, count, seed):
    cases = list(fixed_cases(pool_base))
    rng = random.Random(seed)
    for _ in range(max(0, count - len(cases))):
        idx = 0
        t1 = {}
        t2 = {}
        for tbl in (t1, t2):
            n_chains = rng.randint(0, 8)
            for _ in range(n_chains):
                utype = rng.choice(TYPE_ORDER)
                bucket = rng.randrange(0, BUCKETS)
                if (utype, bucket) in tbl:
                    continue
                length = rng.randint(1, 3)
                chain = []
                for _ in range(length):
                    chain.append(pool_base + idx * NODE_STRIDE)
                    idx += 1
                tbl[(utype, bucket)] = chain
        cases.append((t1, t2))
    return cases


def verify(machine, log, entries1, entries2, claim=None):
    machine.mu.mem_write(TBL1, b"\x00" * (6 * BUCKETS * 4))
    machine.mu.mem_write(TBL2, b"\x00" * (6 * BUCKETS * 4))
    for table_map, base in ((entries1, TBL1), (entries2, TBL2)):
        for (utype, bucket), chain in table_map.items():
            slot = base + ((utype << 7) + bucket) * 4
            machine.w32(slot, chain[0])
            for i, addr in enumerate(chain):
                nxt = chain[i + 1] if i + 1 < len(chain) else 0
                machine.w32(addr + NEXT_OFF, nxt)

    log.clear()
    want_calls, want_cleared = simulate(entries1, entries2, claim)
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000
    machine.call(FUNC, limit=CALL_LIMIT)

    diffs = []
    if log != want_calls:
        diffs.append(f"calls len={len(log)} want {len(want_calls)}")
    rem1 = bytes(machine.mu.mem_read(TBL1, 6 * BUCKETS * 4))
    rem2 = bytes(machine.mu.mem_read(TBL2, 6 * BUCKETS * 4))
    is_cleared = (rem1 == b"\x00" * len(rem1)) and (rem2 == b"\x00" * len(rem2))
    if is_cleared != want_cleared:
        diffs.append(f"tables cleared={is_cleared} want {want_cleared}")
    mu = machine.mu
    for reg_name, reg_id in (
        ("EBX", UC_X86_REG_EBX),
        ("EBP", UC_X86_REG_EBP),
        ("ESI", UC_X86_REG_ESI),
        ("EDI", UC_X86_REG_EDI),
    ):
        val = mu.reg_read(reg_id)
        if val:
            diffs.append(f"{reg_name}={val:#x} want 0")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, log, cases, claim=None):
    for e1, e2 in cases:
        verify(machine, log, e1, e2, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_004659c0 (client_units_free_all)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=30, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    exe_path = Path(args.exe)
    digest = hashlib.sha256(exe_path.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(str(exe_path))
    pool_base = machine.alloc(64 * NODE_STRIDE)
    log = []

    def on_free(e):
        log.append(e.mu.reg_read(UC_X86_REG_ESI))
        return 0

    machine.hook(CALLEE, on_free, 0)
    cases = build_cases(pool_base, args.count, args.seed)
    run_suite(machine, log, cases)
    print(f"FUN_004659c0 (client_units_free_all): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, log, cases, claim=claim)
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
