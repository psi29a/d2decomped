#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0041f9e0: Decode one Storm SLog record frame using a 0x3a80 stack record.

    cd tools/emu && .venv/bin/python slog_record_decode_frame.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041f9e0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0041F9E0
BITS_INIT = 0x0041D880
CTOR_CLEAR = 0x0041F950
DECODE_FN = 0x0041F740
DTOR_FN = 0x0041F6A0
CALL_LIMIT = 20000

CLAIMS = (
    "wrong_src_arg",
    "skip_ctor_clear",
    "wrong_decode_dst",
    "wrong_decode_len",
    "skip_store_out_len",
    "skip_dtor_call",
)


def model(dst, in_len, src, dec_ret, defect=None):
    events = []
    s = 0 if defect == "wrong_src_arg" else (src & 0xFFFFFFFF)
    events.append(("bits_init", s))
    if defect != "skip_ctor_clear":
        events.append(("ctor", 0x3A74))
    d = 0 if defect == "wrong_decode_dst" else (dst & 0xFFFFFFFF)
    il = 0 if defect == "wrong_decode_len" else (in_len & 0xFFFFFFFF)
    events.append(("decode", d, il, True))
    if defect != "skip_dtor_call":
        events.append(("dtor", True))
    out_len = (in_len & 0xFFFFFFFF) if defect == "skip_store_out_len" else (dec_ret & 0xFFFFFFFF)
    return (tuple(events), out_len)


def fixed_cases():
    return [
        (0x1000, 64, 0x2000, 48),
        (0x3000, 0, 0x4000, 0),
        (0x5555, 1024, 0x6666, 512),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        cases.append((
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x41F9E0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    len_box = machine.alloc(0x10)
    state = {"events": [], "bits_ptr": 0, "rec_ptr": 0, "dec_ret": 0}

    def on_bits_init(e):
        state["bits_ptr"] = e.mu.reg_read(UC_X86_REG_ECX)
        state["events"].append(("bits_init", e.arg(0)))
        return 0

    def on_ctor(e):
        state["rec_ptr"] = e.mu.reg_read(UC_X86_REG_ECX)
        state["events"].append(("ctor", state["bits_ptr"] - state["rec_ptr"]))
        return 0

    def on_decode(e):
        rec = e.mu.reg_read(UC_X86_REG_ECX)
        state["events"].append((
            "decode",
            e.arg(0),
            e.arg(1),
            rec == state["rec_ptr"] and e.arg(2) == state["bits_ptr"],
        ))
        return state["dec_ret"]

    def on_dtor(e):
        state["events"].append(("dtor", e.mu.reg_read(UC_X86_REG_ECX) == state["rec_ptr"]))
        return 0

    machine.hook(BITS_INIT, on_bits_init, 1)
    machine.hook(CTOR_CLEAR, on_ctor, 0)
    machine.hook(DECODE_FN, on_decode, 3)
    machine.hook(DTOR_FN, on_dtor, 0)

    cases = gen_cases(args.count, args.seed)
    observed = []
    for dst, in_len, src, dec_ret in cases:
        state["events"].clear()
        state["bits_ptr"] = 0
        state["rec_ptr"] = 0
        state["dec_ret"] = dec_ret
        machine.w32(len_box, in_len)

        machine.call(FUNC, src, 0, 0, ecx=dst, edx=len_box, limit=CALL_LIMIT)
        got = (tuple(state["events"]), machine.r32(len_box))
        want = model(dst, in_len, src, dec_ret)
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
