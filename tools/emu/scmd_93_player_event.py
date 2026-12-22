#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0045dd10: unpack S->C 0x93 player-event packet and forward to FUN_004c7990.

    cd tools/emu && .venv/bin/python scmd_93_player_event.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0045dd10..0x0045dd55, 70 bytes, fastcall RET, 2 callees):
- Input: ECX = 8-byte packet pointer.
- Reads u32 [pkt+1], u8 [pkt+5] (subtracting 0x100 only when > 0x80),
  u8 [pkt+6], and u8 [pkt+7] (written into the low byte of [ebp-4], whose
  upper 3 bytes retain initial ECX = pkt).
- Looks up unit = client_unit_find(u32 [pkt+1], 0). When non-null, calls
  FUN_004c7990(ECX=unit, EDX=adj_b5, u8 [pkt+6], (pkt & 0xffffff00) | b7).

# gaps-runs: 0045dd10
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
FUNC = 0x0045DD10
FIND_UNIT = 0x00463990
EVENT_FN = 0x004C7990
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_unit_type",
    "wrong_unit_id_offset",
    "signed_at_0x80",
    "no_sign_convert",
    "swap_b6_b7",
    "call_on_null_unit",
)


class CaseFailure(Exception):
    pass


def simulate(pkt, pkt_ptr, unit_ptr, claim=None):
    u_id = struct.unpack_from("<I", pkt, 2 if claim == "wrong_unit_id_offset" else 1)[0]
    u_type = 1 if claim == "wrong_unit_type" else 0
    finds = [(u_id, u_type)]
    if unit_ptr == 0 and claim != "call_on_null_unit":
        return finds, []
    b5 = pkt[5]
    if claim == "signed_at_0x80":
        adj = (b5 - 0x100) & 0xFFFFFFFF if b5 >= 0x80 else b5
    elif claim == "no_sign_convert":
        adj = b5
    else:
        adj = (b5 - 0x100) & 0xFFFFFFFF if b5 > 0x80 else b5
    b6 = pkt[6]
    b7 = pkt[7]
    if claim == "swap_b6_b7":
        b6, b7 = b7, b6
    arg1 = (pkt_ptr & 0xFFFFFF00) | b7
    return finds, [(unit_ptr, adj, b6, arg1)]


def fixed_cases():
    def mk(uid, b5, b6, b7):
        return struct.pack("<BIBBB", 0x93, uid, b5, b6, b7)

    return [
        (mk(0x11223344, 0x80, 0x05, 0x0A), 0x20010000),
        (mk(0x55667788, 0x81, 0x12, 0x34), 0x20020000),
        (mk(0xAABBCCDD, 0xFF, 0x01, 0x02), 0),
        (mk(0x01020304, 0x7F, 0xFE, 0x03), 0x20030000),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        pkt = bytes(rng.randrange(0, 256) for _ in range(8))
        u_ptr = 0 if rng.random() < 0.3 else rng.randrange(0x1000, 0x7FFF0000)
        cases.append((pkt, u_ptr))
    return cases


def verify(machine, state, pkt_ptr, case, claim=None):
    pkt, u_ptr = case
    mu = machine.mu
    mu.mem_write(pkt_ptr, pkt)
    state["finds"].clear()
    state["events"].clear()
    state["unit"] = u_ptr

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, ecx=pkt_ptr, limit=CALL_LIMIT)

    want_finds, want_events = simulate(pkt, pkt_ptr, u_ptr, claim)
    diffs = []
    if state["finds"] != want_finds:
        diffs.append(f"finds={state['finds']} want {want_finds}")
    if state["events"] != want_events:
        diffs.append(f"events={state['events']} want {want_events}")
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
    ap = argparse.ArgumentParser(description="Oracle for FUN_0045dd10 (scmd_93_player_event)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"finds": [], "events": [], "unit": 0}

    def on_find(e):
        state["finds"].append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return state["unit"]

    def on_event(e):
        state["events"].append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0),
            e.arg(1),
        ))
        return 0

    machine.hook(FIND_UNIT, on_find, 0)
    machine.hook(EVENT_FN, on_event, 2)
    pkt_ptr = machine.alloc(0x20)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, pkt_ptr, cases)
    print(f"FUN_0045dd10 (scmd_93_player_event): {len(cases)} cases ok")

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
