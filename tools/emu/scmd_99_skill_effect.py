#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045de80: unpack S->C 0x99 skill-effect-on-unit packet and call FUN_004ca200.

    cd tools/emu && .venv/bin/python scmd_99_skill_effect.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0045de80..0x0045debe, 63 bytes, fastcall RET, 2 callees):
- Input: ECX = 16-byte packet pointer.
- Looks up caster = client_unit_find(ECX=u32 [pkt+2], EDX=u8 [pkt+1]); returns
  if null.
- Looks up target = client_unit_find(ECX=u32 [pkt+0xa], EDX=u8 [pkt+9]);
  returns if null.
- Calls FUN_004ca200(ECX=caster, EDX=u16 [pkt+6], u8 [pkt+8], target,
  u16 [pkt+0xe]) (fastcall RET 0xc).

# gaps-runs: 0045de80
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
FUNC = 0x0045DE80
FIND_UNIT = 0x00463990
APPLY_FX = 0x004CA200
CALL_LIMIT = 50000

CLAIMS = (
    "swap_caster_and_target",
    "skip_target_null_check",
    "second_find_even_if_caster_null",
    "wrong_skill_offset",
    "wrong_level_arg",
    "wrong_param_u16",
)


class CaseFailure(Exception):
    pass


def simulate(pkt, caster_ptr, target_ptr, claim=None):
    c_type = pkt[1]
    c_id = struct.unpack_from("<I", pkt, 2)[0]
    skill = struct.unpack_from("<H", pkt, 8 if claim == "wrong_skill_offset" else 6)[0]
    level = (pkt[8] ^ 1) if claim == "wrong_level_arg" else pkt[8]
    t_type = pkt[9]
    t_id = struct.unpack_from("<I", pkt, 0xA)[0]
    extra = struct.unpack_from("<H", pkt, 0xE)[0]
    if claim == "wrong_param_u16":
        extra ^= 1

    finds = [(c_id, c_type)]
    if caster_ptr == 0:
        if claim == "second_find_even_if_caster_null":
            finds.append((t_id, t_type))
        return finds, []
    finds.append((t_id, t_type))
    if target_ptr == 0 and claim != "skip_target_null_check":
        return finds, []
    if claim == "swap_caster_and_target":
        return finds, [(target_ptr, skill, level, caster_ptr, extra)]
    return finds, [(caster_ptr, skill, level, target_ptr, extra)]


def fixed_cases():
    def mk(ct, cid, sk, lv, tt, tid, ex):
        return struct.pack("<BBIHBB", 0x99, ct, cid, sk, lv, tt) + struct.pack("<IH", tid, ex)
    return [
        (mk(1, 0x101, 84, 16, 0, 0x202, 0x1234), 0x20010000, 0x20020000),
        (mk(0, 0x111, 55, 7, 1, 0x222, 0xABCD), 0, 0x20020000),
        (mk(0, 0x333, 99, 1, 1, 0x444, 0x0001), 0x20010000, 0),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        pkt = bytes(rng.randrange(0, 256) for _ in range(16))
        c_ptr = 0 if rng.random() < 0.2 else rng.randrange(0x1000, 0x7FFF0000)
        t_ptr = 0 if rng.random() < 0.2 else rng.randrange(0x1000, 0x7FFF0000)
        cases.append((pkt, c_ptr, t_ptr))
    return cases


def verify(machine, state, pkt_ptr, case, claim=None):
    pkt, c_ptr, t_ptr = case
    mu = machine.mu
    mu.mem_write(pkt_ptr, pkt)
    state["finds"].clear()
    state["fx"].clear()
    state["ret_seq"] = [c_ptr, t_ptr]

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, ecx=pkt_ptr, limit=CALL_LIMIT)

    want_finds, want_fx = simulate(pkt, c_ptr, t_ptr, claim)
    diffs = []
    if state["finds"] != want_finds:
        diffs.append(f"finds={state['finds']} want {want_finds}")
    if state["fx"] != want_fx:
        diffs.append(f"fx={state['fx']} want {want_fx}")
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
    ap = argparse.ArgumentParser(description="Oracle for FUN_0045de80 (scmd_99_skill_effect)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"finds": [], "fx": [], "ret_seq": []}

    def on_find(e):
        state["finds"].append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return state["ret_seq"].pop(0)

    def on_fx(e):
        state["fx"].append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0), e.arg(1), e.arg(2),
        ))
        return 0

    machine.hook(FIND_UNIT, on_find, 0)
    machine.hook(APPLY_FX, on_fx, 3)
    pkt_ptr = machine.alloc(0x20)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, pkt_ptr, cases)
    print(f"FUN_0045de80 (scmd_99_skill_effect): {len(cases)} cases ok")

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
