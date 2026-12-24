#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00421cb0: Append little-endian bytes of an SBig integer to a growable byte buffer, trimming trailing zero bytes in the final word.

    cd tools/emu && .venv/bin/python sbig_to_le_bytes.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00421cb0
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00421CB0
GROW_STEP = 0x00421160
RESIZE = 0x004211C0
CALL_LIMIT = 100000

CLAIMS = (
    "keep_trailing_zeros",
    "skip_mid_zeros",
    "no_offset",
    "wrong_round_up",
    "skip_grow_step",
    "wrong_byte_shift",
)


def model(words, offset, used, init_cap, init_len, init_step, grow_ret, defect=None):
    eff_off = 0 if defect == "no_offset" else offset
    n_words = (used - eff_off) & 0xFFFFFFFF
    total_bytes = (n_words * 4) & 0xFFFFFFFF

    cap = init_cap
    length = init_len
    out = bytearray()
    grow_calls = []
    resize_calls = []

    if total_bytes > 0:
        for b_idx in range(total_bytes):
            w_idx = b_idx >> 2
            lane = b_idx & 3
            abs_idx = (eff_off + w_idx) & 0xFFFFFFFF
            val = words[abs_idx] if abs_idx < used else 0
            shift = (3 - lane) * 8 if defect == "wrong_byte_shift" else lane * 8
            shifted = (val & 0xFFFFFFFF) >> shift
            if shifted == 0:
                if defect == "skip_mid_zeros":
                    continue
                if defect != "keep_trailing_zeros" and (w_idx + 1) >= n_words:
                    continue
            need = length + 1
            if need > cap:
                step = init_step
                if step == 0:
                    if defect != "skip_grow_step":
                        grow_calls.append(need)
                    step = grow_ret
                rem = need % step
                if rem != 0:
                    target = need if defect == "wrong_round_up" else need + (step - rem)
                else:
                    target = need
                resize_calls.append(target)
                cap = target
            out.append(shifted & 0xFF)
            length += 1

    return (bytes(out), length, cap, tuple(grow_calls), tuple(resize_calls))


def fixed_cases():
    return [
        ((0x12345678,), 1, 1, 0, 0, 4, 8),
        ((0x00001234,), 0, 1, 0, 0, 0, 5),
        ((0xAAAAAAAA, 0x00000000, 0x00050001), 1, 3, 2, 1, 3, 4),
        ((0, 0), 0, 2, 16, 0, 4, 4),
        ((0x89ABCDEF,), 0, 1, 1, 0, 0, 3),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        used = rng.randint(0, 8)
        offset = rng.randint(0, used)
        words = tuple(
            rng.choice((0, rng.randint(1, 0xFF), rng.randint(1, 0xFFFF), rng.getrandbits(32)))
            for _ in range(used)
        )
        init_len = rng.randint(0, 4)
        init_cap = init_len + rng.randint(0, 6)
        init_step = rng.choice((0, 0, 1, 3, 4, 8))
        grow_ret = rng.choice((2, 4, 5, 8))
        cases.append((words, offset, used, init_cap, init_len, init_step, grow_ret))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x421CB0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    out_struct = machine.alloc(0x20)
    sbig_struct = machine.alloc(0x20)
    sbig_data = machine.alloc(0x200)
    out_data = machine.alloc(0x1000)

    state = {"grow": [], "resize": [], "grow_ret": 4}

    def on_grow(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == out_struct
        state["grow"].append(e.arg(0))
        return state["grow_ret"]

    def on_resize(e):
        assert e.mu.reg_read(UC_X86_REG_ECX) == out_struct
        target = e.arg(0)
        state["resize"].append(target)
        e.w32(out_struct, target)
        return 0

    machine.hook(GROW_STEP, on_grow, 1)
    machine.hook(RESIZE, on_resize, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for words, offset, used, init_cap, init_len, init_step, grow_ret in cases:
        machine.mu.mem_write(out_data, b"\x00" * 0x200)
        if words:
            machine.mu.mem_write(sbig_data, struct.pack(f"<{len(words)}I", *(w & 0xFFFFFFFF for w in words)))
        machine.mu.mem_write(out_struct, struct.pack("<4I", init_cap, init_len, out_data, init_step))
        machine.mu.mem_write(sbig_struct, struct.pack("<5I", 0, used, sbig_data, 0, offset))
        state["grow"].clear()
        state["resize"].clear()
        state["grow_ret"] = grow_ret
        machine.call(FUNC, out_struct, sbig_struct, limit=CALL_LIMIT)
        cap = machine.r32(out_struct)
        length = machine.r32(out_struct + 4)
        written = machine.read(out_data + init_len, length - init_len)
        actuals.append((written, length, cap, tuple(state["grow"]), tuple(state["resize"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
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
