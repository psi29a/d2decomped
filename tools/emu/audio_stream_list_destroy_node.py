#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00419b90: Destroy and free an audio-stream list node, returning its next node or 0.

    cd tools/emu && .venv/bin/python audio_stream_list_destroy_node.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00419b90
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00419B90
AUDIO_STREAM_DTOR = 0x004199A0
SMEM_FREE = 0x00412650
TAG_PTR = 0x00708408
LINE_NEG2 = 0xFFFFFFFE
CALL_LIMIT = 20000

CLAIMS = (
    "no_clamp_negative_next",
    "wrong_null_node_source",
    "skip_dtor_call",
    "skip_free_call",
    "wrong_free_tag",
    "wrong_free_line",
)


def fixed_cases():
    return [
        (True, 0x12345678, 0x99999999),
        (True, 0, 0x11111111),
        (True, 0x80000001, 0x22222222),
        (False, 0x33333333, 0x44444444),
        (False, 0x55555555, 0x80000000),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        has_node = rng.random() < 0.7
        n_next = rng.choice([0, 0x80000000, 0xFFFFFFFF, rng.getrandbits(31) | 1])
        l_next = rng.choice([0, 0x80000000, 0xFFFFFFFF, rng.getrandbits(31) | 1])
        out.append((has_node, n_next, l_next))
    return out


def model(has_node, n_next, l_next, node_addr, defect=None):
    if has_node:
        raw = n_next & 0xFFFFFFFF
        arg_node = node_addr
    else:
        raw = (n_next & 0xFFFFFFFF) if defect == "wrong_null_node_source" else (l_next & 0xFFFFFFFF)
        arg_node = 0
    if defect == "no_clamp_negative_next":
        ret = raw
    else:
        sraw = raw - 0x100000000 if raw >= 0x80000000 else raw
        ret = raw if sraw > 0 else 0
    events = []
    if defect != "skip_dtor_call":
        events.append(("dtor", arg_node))
    if defect != "skip_free_call":
        tag = (TAG_PTR + 4) if defect == "wrong_free_tag" else TAG_PTR
        line = 0xFFFFFFFF if defect == "wrong_free_line" else LINE_NEG2
        events.append(("free", arg_node, tag, line, 0))
    return (ret, tuple(events))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x419B90)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    list_addr = machine.alloc(0x20)
    node_addr = machine.alloc(0x20)
    events = []

    def on_dtor(e):
        events.append(("dtor", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_free(e):
        events.append(("free", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    machine.hook(AUDIO_STREAM_DTOR, on_dtor, 0)
    machine.hook(SMEM_FREE, on_free, 4)

    cases = fixed_cases() + gen_cases(args.count, args.seed)
    actuals = []
    for has_node, n_next, l_next in cases:
        events.clear()
        machine.w32(node_addr + 4, n_next)
        machine.w32(list_addr + 8, l_next)
        ret = machine.call(FUNC, node_addr if has_node else 0, ecx=list_addr, limit=CALL_LIMIT)
        actuals.append((ret, tuple(events)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c, node_addr)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, node_addr, defect=defect)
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
