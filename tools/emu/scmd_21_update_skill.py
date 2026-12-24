#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045dcd0: unpack S->C 0x21 update-skill packet, call FUN_00647280, and tail-clear 0x7c0c3c.

    cd tools/emu && .venv/bin/python scmd_21_update_skill.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0045dcd0..0x0045dd0f, 64 bytes, fastcall RET, 2 callees + tail jump):
- Input: ECX = 12-byte packet pointer.
- Looks up unit = client_unit_find(ECX=u32 [pkt+3], EDX=u8 [pkt+1]); returns
  without calling FUN_00647280 or clearing [0x7c0c3c] when null.
- Otherwise calls FUN_00647280(unit, u16 [pkt+7], u8 [pkt+9], u8 [pkt+2],
  0x6d69e4, 0xa8c) (stdcall RET 0x18) and tail-jumps to clear_7c0c3c
  (FUN_004aa8f0), which zeroes [0x7c0c3c].

# gaps-runs: 0045dcd0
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
FUNC = 0x0045DCD0
FIND_UNIT = 0x00463990
SET_SKILL = 0x00647280
ADDR_CLEAR = 0x007C0C3C
FILE_STR = 0x006D69E4
LINE_NO = 0x0A8C
CALL_LIMIT = 50000

CLAIMS = (
    "clear_global_on_null_unit",
    "skip_clear_global_on_hit",
    "swap_level_and_bonus",
    "wrong_skill_offset",
    "wrong_line_number",
    "wrong_unit_id_offset",
)


class CaseFailure(Exception):
    pass


def simulate(pkt, unit_ptr, init_g, claim=None):
    u_type = pkt[1]
    u_id = struct.unpack_from("<I", pkt, 2 if claim == "wrong_unit_id_offset" else 3)[0]
    finds = [(u_id, u_type)]
    if unit_ptr == 0:
        out_g = 0 if claim == "clear_global_on_null_unit" else init_g
        return finds, [], out_g
    skill = struct.unpack_from("<H", pkt, 6 if claim == "wrong_skill_offset" else 7)[0]
    b9 = pkt[9]
    b2 = pkt[2]
    if claim == "swap_level_and_bonus":
        b9, b2 = b2, b9
    line = (LINE_NO + 1) if claim == "wrong_line_number" else LINE_NO
    out_g = init_g if claim == "skip_clear_global_on_hit" else 0
    return finds, [(unit_ptr, skill, b9, b2, FILE_STR, line)], out_g


def fixed_cases():
    def mk(ut, b2, uid, sk, b9):
        return struct.pack("<BBBIHB", 0x21, ut, b2, uid, sk, b9) + b"\x00\x00"
    return [
        (mk(0, 0x05, 0x11223344, 0x0036, 0x14), 0x20010000, 0xCAFEBABE),
        (mk(1, 0x02, 0x55667788, 0x0100, 0x0A), 0, 0x12345678),
        (mk(0, 0xFF, 0x00000001, 0xFFFF, 0x01), 0x20020000, 0x00000001),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        pkt = bytes(rng.randrange(0, 256) for _ in range(12))
        u_ptr = 0 if rng.random() < 0.3 else rng.randrange(0x1000, 0x7FFF0000)
        init_g = rng.randrange(1, 0x100000000)
        cases.append((pkt, u_ptr, init_g))
    return cases


def verify(machine, state, pkt_ptr, case, claim=None):
    pkt, u_ptr, init_g = case
    mu = machine.mu
    mu.mem_write(pkt_ptr, pkt)
    machine.w32(ADDR_CLEAR, init_g)
    state["finds"].clear()
    state["calls"].clear()
    state["unit"] = u_ptr

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, ecx=pkt_ptr, limit=CALL_LIMIT)

    want_finds, want_calls, want_g = simulate(pkt, u_ptr, init_g, claim)
    diffs = []
    if state["finds"] != want_finds:
        diffs.append(f"finds={state['finds']} want {want_finds}")
    if state["calls"] != want_calls:
        diffs.append(f"calls={state['calls']} want {want_calls}")
    if machine.r32(ADDR_CLEAR) != want_g:
        diffs.append(f"g={machine.r32(ADDR_CLEAR):#x} want {want_g:#x}")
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
    ap = argparse.ArgumentParser(description="Oracle for FUN_0045dcd0 (scmd_21_update_skill)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"finds": [], "calls": [], "unit": 0}

    def on_find(e):
        state["finds"].append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return state["unit"]

    def on_set_skill(e):
        state["calls"].append((e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5)))
        return 0

    machine.hook(FIND_UNIT, on_find, 0)
    machine.hook(SET_SKILL, on_set_skill, 6)
    pkt_ptr = machine.alloc(0x20)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, pkt_ptr, cases)
    print(f"FUN_0045dcd0 (scmd_21_update_skill): {len(cases)} cases ok")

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
