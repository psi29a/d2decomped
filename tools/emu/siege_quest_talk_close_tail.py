#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00586d88: Act 5 Q1 (Siege) Larzuk talk-close tail after prologue at 0x586d80.

    cd tools/emu && .venv/bin/python siege_quest_talk_close_tail.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00586d88
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00586D88
QUEST_SEND = 0x00544300
CB_ADDR = 0x00586C80
LARZUK_CLASS = 0x01FF
CALL_LIMIT = 20000

CLAIMS = (
    "skip_null_guard",
    "wrong_npc_class",
    "skip_flag8_branch",
    "wrong_edx_flag8",
    "skip_flag16_branch",
    "skip_clear_flags",
)


def model(has_npc, npc_class, f8, f16, init_q14, defect=None):
    if not has_npc and defect != "skip_null_guard":
        return ((), f8, f16, init_q14)
    want_cls = 0x01FE if defect == "wrong_npc_class" else LARZUK_CLASS
    if npc_class != want_cls:
        return ((), f8, f16, init_q14)
    calls = []
    q14 = init_q14
    out8, out16 = f8, f16
    if f8 == 1 and defect != "skip_flag8_branch":
        q14 = 0
        edx = 2 if defect == "wrong_edx_flag8" else 1
        calls.append((edx, 0, CB_ADDR, 1))
        if defect != "skip_clear_flags":
            out8 = 0
    if f16 == 1 and defect != "skip_flag16_branch":
        q14 = 0
        calls.append((4, 0, CB_ADDR, 1))
        if defect != "skip_clear_flags":
            out16 = 0
    return (tuple(calls), out8, out16, q14)


def fixed_cases():
    return [
        (False, LARZUK_CLASS, 1, 1, 7),
        (True, 0x0100, 1, 1, 9),
        (True, LARZUK_CLASS, 0, 0, 5),
        (True, LARZUK_CLASS, 1, 0, 3),
        (True, LARZUK_CLASS, 0, 1, 4),
        (True, LARZUK_CLASS, 1, 1, 6),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        has_npc = rng.choice([True, True, True, False])
        cls = rng.choice([LARZUK_CLASS, LARZUK_CLASS, rng.randint(0, 0x3FF)])
        f8 = rng.choice([0, 1, 2])
        f16 = rng.choice([0, 1, 2])
        q14 = rng.randint(1, 255)
        cases.append((has_npc, cls, f8, f16, q14))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x586D88)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    quest = machine.alloc(0x40)
    qdata = machine.alloc(0x40)
    npc = machine.alloc(0x20)
    machine.w32(quest + 0x18, qdata)
    calls = []

    def on_send(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == quest
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        calls.append((edx, e.arg(0), e.arg(1), e.arg(2)))
        return 0

    machine.hook(QUEST_SEND, on_send, 3)

    cases = gen_cases(args.count, args.seed)
    observed = []
    for has_npc, cls, f8, f16, q14 in cases:
        calls.clear()
        machine.mu.mem_write(quest + 0x14, bytes([q14 & 0xFF]))
        machine.mu.mem_write(qdata + 0x08, bytes([f8 & 0xFF]))
        machine.mu.mem_write(qdata + 0x16, bytes([f16 & 0xFF]))
        machine.w32(npc + 0x04, cls & 0xFFFF)

        eax_val = npc if has_npc else 0
        eflags = 0x40 if not has_npc else 0
        machine.call(
            FUNC,
            emu.RET_MAGIC,
            ecx=quest,
            regs={"eax": eax_val, "ebx": 0, "eflags": eflags},
            limit=CALL_LIMIT,
        )

        got = (
            tuple(calls),
            machine.read(qdata + 0x08, 1)[0],
            machine.read(qdata + 0x16, 1)[0],
            machine.read(quest + 0x14, 1)[0],
        )
        want = model(has_npc, cls, f8, f16, q14)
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
