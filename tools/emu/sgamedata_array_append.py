#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00450ed0: append one 0x1df4-byte SGAMEDATA record to TSGrowableArray.

    cd tools/emu && .venv/bin/python sgamedata_array_append.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x00450ed0..0x00450f47, 120 bytes, thiscall RET, 2 callees):
- Input: ECX = array header ([+0]=cap, [+4]=count, [+8]=data, [+0xc]=step).
- If count + 1 > cap (unsigned): gets step from [+0xc] or FUN_00450810(arr, count+1),
  rounds count+1 up to a multiple of step, calls FUN_00450d90(arr, new_cap).
- Computes slot = data + count * 0x1df4; if non-null zeroes dwords +4..+0x10.
- Increments count ([+4]) and returns slot.

# gaps-runs: 00450ed0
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
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00450ED0
GET_STEP = 0x00450810
RESIZE = 0x00450D90
STRIDE = 0x1DF4
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_stride",
    "grow_when_equal_cap",
    "skip_step_helper",
    "no_round_up",
    "zero_offset_0",
    "skip_count_inc",
)


class CaseFailure(Exception):
    pass


def simulate(case, arr_ptr, buf_ptr, claim=None):
    cap, count, step, helper_step = case
    need = count + 1
    step_calls = []
    resize_calls = []
    need_grow = (need >= cap) if claim == "grow_when_equal_cap" else (need > cap)
    if need_grow:
        st = step
        if st == 0:
            if claim == "skip_step_helper":
                st = 1
            else:
                step_calls.append((arr_ptr, need))
                st = helper_step
        rem = need % st
        if rem != 0 and claim != "no_round_up":
            need = need + (st - rem)
        resize_calls.append((arr_ptr, need))
    stride = (STRIDE + 4) if claim == "wrong_stride" else STRIDE
    slot = buf_ptr + count * stride
    out_count = count if claim == "skip_count_inc" else count + 1
    w0 = 0 if claim == "zero_offset_0" else 0x11111111
    slot_words = (w0, 0, 0, 0, 0, 0x66666666)
    return slot, out_count, step_calls, resize_calls, slot_words


def fixed_cases():
    # (cap, count, step, helper_step) — keep count <= 3 so buf fits 4 * 0x1df4
    return [
        (3, 2, 4, 4),   # need == cap (3 == 3): no grow
        (2, 2, 4, 4),   # need 3 > cap 2, step 4 -> round up to 4
        (1, 1, 0, 4),   # step == 0 -> call helper (returns 4), round 2 up to 4
        (0, 0, 0, 2),   # empty array, need 1, helper 2 -> round up to 2
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cnt = rng.randrange(0, 4)
        cap = rng.randrange(0, 6)
        step = rng.choice((0, 0, 1, 2, 4, 8))
        hstep = rng.choice((1, 2, 4, 8))
        cases.append((cap, cnt, step, hstep))
    return cases


def verify(machine, state, arr_ptr, buf_ptr, case, claim=None):
    cap, count, step, helper_step = case
    mu = machine.mu
    arr = machine.view("sgamedata_array", arr_ptr)
    arr.cap, arr.count, arr.data, arr.step = cap, count, buf_ptr, step
    slot_addr = buf_ptr + count * STRIDE
    mu.mem_write(slot_addr, struct.pack("<6I", 0x11111111, 0x22222222, 0x33333333, 0x44444444, 0x55555555, 0x66666666))

    state["step_calls"].clear()
    state["resize_calls"].clear()
    state["helper_step"] = helper_step

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    got = machine.call(FUNC, ecx=arr_ptr, limit=CALL_LIMIT)

    want_slot, want_cnt, want_step, want_res, want_words = simulate(case, arr_ptr, buf_ptr, claim)
    got_cnt = arr.count
    got_words = struct.unpack("<6I", mu.mem_read(slot_addr, 24))
    diffs = []
    if got != want_slot:
        diffs.append(f"ret={got:#x} want {want_slot:#x}")
    if got_cnt != want_cnt:
        diffs.append(f"count={got_cnt} want {want_cnt}")
    if state["step_calls"] != want_step:
        diffs.append(f"step={state['step_calls']} want {want_step}")
    if state["resize_calls"] != want_res:
        diffs.append(f"resize={state['resize_calls']} want {want_res}")
    if got_words != want_words:
        diffs.append(f"words={got_words} want {want_words}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, arr_ptr, buf_ptr, cases, claim=None):
    for case in cases:
        verify(machine, state, arr_ptr, buf_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_00450ed0 (sgamedata_array_append)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    arr_ptr = machine.alloc(0x20)
    buf_ptr = machine.alloc(STRIDE * 5)
    state = {"step_calls": [], "resize_calls": [], "helper_step": 1}

    def on_step(e):
        state["step_calls"].append((e.mu.reg_read(UC_X86_REG_ECX), e.arg(0)))
        return state["helper_step"]

    def on_resize(e):
        a = e.mu.reg_read(UC_X86_REG_ECX)
        new_cap = e.arg(0)
        state["resize_calls"].append((a, new_cap))
        e.w32(a, new_cap)
        return 0

    machine.hook(GET_STEP, on_step, 1)
    machine.hook(RESIZE, on_resize, 1)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, arr_ptr, buf_ptr, cases)
    print(f"FUN_00450ed0 (sgamedata_array_append): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, arr_ptr, buf_ptr, cases, claim=claim)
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
