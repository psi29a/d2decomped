#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0047ad10: clear chat input state, mark message handled, and call FUN_00420290.

    cd tools/emu && .venv/bin/python chat_input_cancel_msg.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0047ad10..0x0047ad52, 67 bytes, stdcall RET 4, 1 callee):
- Inputs: [EBP+8] = msg pointer.
- Clears u16 [0x7bc850] = 0 and u16 [0x7bb5f8] = 0; stores [0x7bb5ec] = -2
  (0xfffffffe).
- If u32 [0x7bb5dc] == 6, also clears u8 [0x7bb5e0] = 0; otherwise leaves it
  untouched.
- Sets [msg+0x18] = 1 (handled) and [msg+0x1c] = 0 (result), then calls
  FUN_00420290(msg) (stdcall RET 4) and returns its EAX.

# gaps-runs: 0047ad10
"""

import argparse
import hashlib
import random
import struct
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
FUNC = 0x0047AD10
CALLEE = 0x00420290
ADDR_MODE = 0x007BB5DC
ADDR_FLAG = 0x007BB5E0
ADDR_STATE = 0x007BB5EC
ADDR_BUF_A = 0x007BB5F8
ADDR_BUF_B = 0x007BC850
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_mode_threshold",
    "always_clear_flag",
    "wrong_state_sentinel",
    "skip_clear_buf_b",
    "wrong_handled_value",
    "wrong_result_value",
    "wrong_return_value",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    mode, init_flag, init_a, init_b, ret_val = case
    out_b = init_b if claim == "skip_clear_buf_b" else 0
    out_a = 0
    out_state = 0xFFFFFFFF if claim == "wrong_state_sentinel" else 0xFFFFFFFE
    cond_mode = 5 if claim == "wrong_mode_threshold" else 6
    if claim == "always_clear_flag":
        out_flag = 0
    else:
        out_flag = 0 if mode == cond_mode else init_flag
    out_handled = 0 if claim == "wrong_handled_value" else 1
    out_result = 1 if claim == "wrong_result_value" else 0
    out_ret = (ret_val ^ 1) if claim == "wrong_return_value" else ret_val
    return out_a, out_b, out_state, out_flag, out_handled, out_result, out_ret


def fixed_cases():
    return [
        (6, 0x5A, 0x1234, 0x5678, 0x11223344),
        (5, 0x5A, 0xABCD, 0xEF01, 0x00000000),
        (0, 0xFF, 0x0001, 0x0002, 0xCAFEBABE),
        (7, 0x01, 0xFFFF, 0x8000, 0x00000001),
        (6, 0x00, 0x0000, 0xFFFF, 0x80000000),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        mode = rng.choice([0, 1, 5, 6, 7, rng.randrange(0, 20)])
        init_flag = rng.randrange(1, 256)
        init_a = rng.randrange(0, 0x10000)
        init_b = rng.randrange(0, 0x10000)
        ret_val = rng.randrange(0, 0x100000000)
        cases.append((mode, init_flag, init_a, init_b, ret_val))
    return cases


def verify(machine, state, msg_ptr, case, claim=None):
    mode, init_flag, init_a, init_b, ret_val = case
    mu = machine.mu
    machine.w32(ADDR_MODE, mode)
    mu.mem_write(ADDR_FLAG, bytes([init_flag]))
    machine.w32(ADDR_STATE, 0x12345678)
    mu.mem_write(ADDR_BUF_A, struct.pack("<H", init_a))
    mu.mem_write(ADDR_BUF_B, struct.pack("<H", init_b))
    machine.w32(msg_ptr + 0x18, 0xDEADBEEF)
    machine.w32(msg_ptr + 0x1C, 0xBAD0F00D)

    state["calls"].clear()
    state["ret"] = ret_val
    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    eax = machine.call(FUNC, msg_ptr, limit=CALL_LIMIT)

    want_a, want_b, want_state, want_flag, want_handled, want_result, want_ret = simulate(case, claim)
    diffs = []
    got_a = machine.r16(ADDR_BUF_A)
    got_b = machine.r16(ADDR_BUF_B)
    got_state = machine.r32(ADDR_STATE)
    got_flag = machine.read(ADDR_FLAG, 1)[0]
    got_handled = machine.r32(msg_ptr + 0x18)
    got_result = machine.r32(msg_ptr + 0x1C)

    if got_a != want_a:
        diffs.append(f"buf_a={got_a:#x} want {want_a:#x}")
    if got_b != want_b:
        diffs.append(f"buf_b={got_b:#x} want {want_b:#x}")
    if got_state != want_state:
        diffs.append(f"state={got_state:#x} want {want_state:#x}")
    if got_flag != want_flag:
        diffs.append(f"flag={got_flag:#x} want {want_flag:#x}")
    if got_handled != want_handled:
        diffs.append(f"handled={got_handled:#x} want {want_handled:#x}")
    if got_result != want_result:
        diffs.append(f"result={got_result:#x} want {want_result:#x}")
    if state["calls"] != [msg_ptr]:
        diffs.append(f"calls={state['calls']} want [{msg_ptr:#x}]")
    if eax != want_ret:
        diffs.append(f"eax={eax:#x} want {want_ret:#x}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, msg_ptr, cases, claim=None):
    for case in cases:
        verify(machine, state, msg_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_0047ad10 (chat_input_cancel_msg)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"calls": [], "ret": 0}

    def on_callee(e):
        state["calls"].append(e.arg(0))
        return state["ret"]

    machine.hook(CALLEE, on_callee, 1)
    msg_ptr = machine.alloc(0x40)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, msg_ptr, cases)
    print(f"FUN_0047ad10 (chat_input_cancel_msg): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, msg_ptr, cases, claim=claim)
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
