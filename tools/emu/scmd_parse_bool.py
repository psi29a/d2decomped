#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_006c3cb0: parse a Storm command-line boolean switch value.

    cd tools/emu && .venv/bin/python scmd_parse_bool.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x006c3cb0..0x006c3d10, 97 bytes, plain RET, no calls):
- Inputs: EAX = CMDDEF record pointer, ECX = pointer to next input byte,
  EDX = pointer to consumed-count dword out.
- First byte of [ECX]:
  - '-' (0x2d): on = 0, *out_consumed = 1.
  - '+' (0x2b): on = 1, *out_consumed = 1.
  - any other byte: on = 0 if (byte [EAX+0x8] & 1) else 1; *out_consumed is
    not written.
- Updates dword [EAX+0x3c] = ([EAX+0x3c] & ~[EAX+0x28]) | (on ? [EAX+0x24] : 0).
- If pointer [EAX+0x2c] is non-null, applies the same clear/set update to
  dword *[EAX+0x2c].

# gaps-runs: 006c3cb0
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
FUNC = 0x006C3CB0
REC_SIZE = 0x48
CALL_LIMIT = 50000

CLAIMS = (
    "swap_plus_minus",
    "invert_default_bit0",
    "write_consumed_on_other",
    "skip_clear_mask",
    "skip_set_bits",
    "skip_target_ptr",
    "target_skips_clear",
    "target_skips_set",
)


class CaseFailure(Exception):
    pass


def simulate(ch, flags_byte, set_val, clr_mask, cur_val, has_ptr, target_val, init_consumed, claim=None):
    consumed = init_consumed
    if ch == 0x2D:
        on = 1 if claim == "swap_plus_minus" else 0
        consumed = 1
    elif ch == 0x2B:
        on = 0 if claim == "swap_plus_minus" else 1
        consumed = 1
    else:
        bit0 = flags_byte & 1
        on = bit0 if claim == "invert_default_bit0" else (0 if bit0 else 1)
        if claim == "write_consumed_on_other":
            consumed = 0

    inv_mask = 0xFFFFFFFF if claim == "skip_clear_mask" else ((~clr_mask) & 0xFFFFFFFF)
    new_val = cur_val & inv_mask
    if on and claim != "skip_set_bits":
        new_val = (new_val | set_val) & 0xFFFFFFFF

    new_target = target_val
    if has_ptr and claim != "skip_target_ptr":
        t_inv = 0xFFFFFFFF if claim == "target_skips_clear" else ((~clr_mask) & 0xFFFFFFFF)
        new_target = target_val & t_inv
        if on and claim != "target_skips_set":
            new_target = (new_target | set_val) & 0xFFFFFFFF

    return consumed, new_val, new_target


def fixed_cases():
    return [
        (0x2D, 0x00, 0x000000F0, 0x000000FF, 0x123456AB, True, 0xAABBCCDD, 0x77),
        (0x2B, 0x01, 0x000000F0, 0x000000FF, 0x123456AB, True, 0xAABBCCDD, 0x77),
        (0x00, 0x00, 0x00000004, 0x0000000C, 0xFFFFFFFF, True, 0xFFFFFFFF, 0x55),
        (0x00, 0x01, 0x00000004, 0x0000000C, 0xFFFFFFFF, True, 0xFFFFFFFF, 0x55),
        (0x41, 0xFE, 0x00010000, 0x00030000, 0x00020001, False, 0xCAFEBABE, 0x99),
        (0x2B, 0x00, 0x80000000, 0x80000000, 0x00000000, False, 0xCAFEBABE, 0x33),
    ]


def build_cases(count, seed):
    cases = list(fixed_cases())
    rng = random.Random(seed)
    for _ in range(max(0, count - len(cases))):
        ch = rng.choice([0x2D, 0x2B, 0x00, 0x20, rng.randrange(0, 256)])
        flags_byte = rng.randrange(0, 256)
        set_val = rng.randrange(0, 1 << 32)
        clr_mask = rng.randrange(0, 1 << 32)
        cur_val = rng.randrange(0, 1 << 32)
        has_ptr = rng.choice([True, False])
        target_val = rng.randrange(0, 1 << 32)
        init_consumed = rng.randrange(0, 1 << 32)
        cases.append((ch, flags_byte, set_val, clr_mask, cur_val, has_ptr, target_val, init_consumed))
    return cases


def verify(machine, addrs, case, claim=None):
    rec_addr, ch_addr, out_addr, tgt_addr = addrs
    ch, flags_byte, set_val, clr_mask, cur_val, has_ptr, target_val, init_consumed = case
    machine.mu.mem_write(rec_addr, b"\x00" * REC_SIZE)
    machine.mu.mem_write(rec_addr + 0x08, bytes([flags_byte & 0xFF]))
    machine.w32(rec_addr + 0x24, set_val)
    machine.w32(rec_addr + 0x28, clr_mask)
    machine.w32(rec_addr + 0x2C, tgt_addr if has_ptr else 0)
    machine.w32(rec_addr + 0x3C, cur_val)
    machine.mu.mem_write(ch_addr, bytes([ch & 0xFF]))
    machine.w32(out_addr, init_consumed)
    machine.w32(tgt_addr, target_val)

    want_consumed, want_val, want_target = simulate(
        ch, flags_byte, set_val, clr_mask, cur_val, has_ptr, target_val, init_consumed, claim
    )
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000
    machine.call(
        FUNC,
        ecx=ch_addr,
        edx=out_addr,
        limit=CALL_LIMIT,
        regs={"eax": rec_addr},
    )

    diffs = []
    got_consumed = machine.r32(out_addr)
    got_val = machine.r32(rec_addr + 0x3C)
    got_target = machine.r32(tgt_addr)
    if got_consumed != want_consumed:
        diffs.append(f"consumed={got_consumed:#x} want {want_consumed:#x}")
    if got_val != want_val:
        diffs.append(f"rec+0x3c={got_val:#x} want {want_val:#x}")
    if got_target != want_target:
        diffs.append(f"*target={got_target:#x} want {want_target:#x}")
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


def run_suite(machine, addrs, cases, claim=None):
    for case in cases:
        verify(machine, addrs, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_006c3cb0 (scmd_parse_bool)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=60, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    exe_path = Path(args.exe)
    digest = hashlib.sha256(exe_path.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(str(exe_path))
    addrs = (machine.alloc(REC_SIZE), machine.alloc(16), machine.alloc(16), machine.alloc(16))
    cases = build_cases(args.count, args.seed)
    run_suite(machine, addrs, cases)
    print(f"FUN_006c3cb0 (scmd_parse_bool): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, addrs, cases, claim=claim)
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
