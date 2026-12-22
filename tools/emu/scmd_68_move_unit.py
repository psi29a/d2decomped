#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045ce30: unpack S->C 0x68 move-to-unit packet, correct position, and call FUN_00480c10.

    cd tools/emu && .venv/bin/python scmd_68_move_unit.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0045ce30..0x0045ce98, 105 bytes, fastcall RET, 2 callees):
- Input: ECX = unit, EDX = 21-byte packet.
- Builds 7-dword struct s = [u8 +0xa, u32 +0xb, u8 +0xf, u8 +0x11,
  i16 +0x12 (sign-extended), u8 +0x14, u8 +0x10].
- Calls client_position_correction (0x4804e0): ECX=unit, EDX=u16 +6,
  stack=(u16 +8, 0, 0, 0).
- Calls FUN_00480c10: ECX=u8 +5, EDX=unit, stack=(&s, 1).

# gaps-runs: 0045ce30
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
FUNC = 0x0045CE30
POS_CORR = 0x004804E0
APPLY_MOVE = 0x00480C10
CALL_LIMIT = 50000

CLAIMS = (
    "swap_xy",
    "zero_extend_velocity",
    "swap_s2_s6",
    "wrong_target_id_offset",
    "wrong_mode_byte",
    "wrong_flag_to_apply",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    unit, pkt = case
    x = struct.unpack_from("<H", pkt, 6)[0]
    y = struct.unpack_from("<H", pkt, 8)[0]
    if claim == "swap_xy":
        x, y = y, x
    corr = [(unit, x, y, 0, 0, 0)]
    s0 = pkt[0xA]
    s1 = struct.unpack_from("<I", pkt, 0xC if claim == "wrong_target_id_offset" else 0xB)[0]
    s2 = pkt[0xF]
    s3 = pkt[0x11]
    if claim == "zero_extend_velocity":
        s4 = struct.unpack_from("<H", pkt, 0x12)[0]
    else:
        s4 = struct.unpack_from("<h", pkt, 0x12)[0] & 0xFFFFFFFF
    s5 = pkt[0x14]
    s6 = pkt[0x10]
    if claim == "swap_s2_s6":
        s2, s6 = s6, s2
    mode = pkt[4] if claim == "wrong_mode_byte" else pkt[5]
    flag = 0 if claim == "wrong_flag_to_apply" else 1
    applies = [(mode, unit, (s0, s1, s2, s3, s4, s5, s6), flag)]
    return corr, applies


def fixed_cases():
    def mk2(mode, x, y, ttype, tid, bf, b10, b11, vel, b14):
        return struct.pack("<BIBHHBIBBBhB", 0x68, 0x11223344, mode, x, y, ttype, tid, bf, b10, b11, vel, b14)

    return [
        (0x20010000, mk2(0x02, 100, 200, 1, 0x55667788, 0x11, 0x22, 0x05, -12, 0x33)),
        (0x20020000, mk2(0x03, 512, 768, 0, 0x01020304, 0xAA, 0xBB, 0x0B, 250, 0x44)),
        (0x20030000, mk2(0x07, 1, 2, 2, 0xAABBCCDD, 0x01, 0x02, 0x02, -32768, 0xFF)),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        pkt = bytes(rng.randrange(0, 256) for _ in range(21))
        cases.append((rng.randrange(0x1000, 0x7FFF0000), pkt))
    return cases


def verify(machine, state, pkt_ptr, case, claim=None):
    unit, pkt = case
    mu = machine.mu
    mu.mem_write(pkt_ptr, pkt)
    state["corr"].clear()
    state["applies"].clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, ecx=unit, edx=pkt_ptr, limit=CALL_LIMIT)

    want_corr, want_applies = simulate(case, claim)
    diffs = []
    if state["corr"] != want_corr:
        diffs.append(f"corr={state['corr']} want {want_corr}")
    if state["applies"] != want_applies:
        diffs.append(f"applies={state['applies']} want {want_applies}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, pkt_ptr, cases, claim=None):
    for case in cases:
        verify(machine, state, pkt_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_0045ce30 (scmd_68_move_unit)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"corr": [], "applies": []}

    def on_corr(e):
        state["corr"].append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0), e.arg(1), e.arg(2), e.arg(3),
        ))
        return 0

    def on_apply(e):
        s_ptr = e.arg(0)
        rec = struct.unpack("<7I", e.mu.mem_read(s_ptr, 28))
        state["applies"].append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            rec,
            e.arg(1),
        ))
        return 0

    machine.hook(POS_CORR, on_corr, 4)
    machine.hook(APPLY_MOVE, on_apply, 2)
    pkt_ptr = machine.alloc(0x40)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, pkt_ptr, cases)
    print(f"FUN_0045ce30 (scmd_68_move_unit): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, pkt_ptr, cases, claim=claim)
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
