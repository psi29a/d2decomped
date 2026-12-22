#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0054c520: C->S 0x47 merc-to-xy packet handler.

    cd tools/emu && .venv/bin/python c2s_merc_to_xy.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0054c520..0x0054c585, 102 bytes, fastcall RET 8, 2 callees):
- Rejects with 3 when length != 13.
- Unpacks merc_id = u32 [pkt+1], x = u16 [pkt+5], y = u16 [pkt+9].
- Calls unit_reach_check (0x548ef0, EAX=player, EBX=0x32, x, y); returns
  non-zero error immediately.
- Calls FUN_0054c430(EAX=merc_id, EBX=player, EDI=game, x, y, 0xd) and returns 0.

# gaps-runs: 0054c520
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0054C520
REACH_CHECK = 0x00548EF0
MERC_CMD = 0x0054C430
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_length_check",
    "wrong_reach_radius",
    "swap_xy_reach",
    "ignore_reach_error",
    "wrong_cmd_id",
    "wrong_merc_id_offset",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    game, player, pkt, length, reach_ret = case
    req_len = 12 if claim == "wrong_length_check" else 13
    if length != req_len:
        return 3, [], []
    merc_id = struct.unpack_from("<I", pkt, 2 if claim == "wrong_merc_id_offset" else 1)[0]
    x = struct.unpack_from("<H", pkt, 5)[0]
    y = struct.unpack_from("<H", pkt, 9)[0]
    rad = 0x30 if claim == "wrong_reach_radius" else 0x32
    rx, ry = (y, x) if claim == "swap_xy_reach" else (x, y)
    reaches = [(player, rad, rx, ry)]
    if reach_ret != 0 and claim != "ignore_reach_error":
        return reach_ret, reaches, []
    cmd_id = 0xC if claim == "wrong_cmd_id" else 0xD
    cmds = [(merc_id, player, game, x, y, cmd_id)]
    return 0, reaches, cmds


def fixed_cases():
    def mk(mid, x, y):
        return struct.pack("<BIHHHH", 0x47, mid, x, 0xAAAA, y, 0xBBBB)

    return [
        (0x1001, 0x2001, mk(0x11223344, 100, 200), 12, 0),
        (0x1002, 0x2002, mk(0x55667788, 300, 400), 13, 2),
        (0x1003, 0x2003, mk(0x12345678, 512, 768), 13, 0),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        pkt = bytes(rng.randrange(0, 256) for _ in range(13))
        length = 13 if rng.random() < 0.8 else rng.choice((0, 9, 12, 14, 17))
        cases.append((
            rng.randrange(0x1000, 0x7FFF0000),
            rng.randrange(0x1000, 0x7FFF0000),
            pkt,
            length,
            rng.choice((0, 0, 0, 1, 2, 3)),
        ))
    return cases


def verify(machine, state, pkt_ptr, case, claim=None):
    game, player, pkt, length, reach_ret = case
    mu = machine.mu
    mu.mem_write(pkt_ptr, pkt)
    state["reaches"].clear()
    state["cmds"].clear()
    state["reach_ret"] = reach_ret

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    got = machine.call(FUNC, pkt_ptr, length, ecx=game, edx=player, limit=CALL_LIMIT)

    want_ret, want_reaches, want_cmds = simulate(case, claim)
    diffs = []
    if got != want_ret:
        diffs.append(f"ret={got} want {want_ret}")
    if state["reaches"] != want_reaches:
        diffs.append(f"reaches={state['reaches']} want {want_reaches}")
    if state["cmds"] != want_cmds:
        diffs.append(f"cmds={state['cmds']} want {want_cmds}")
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
    ap = argparse.ArgumentParser(description="Oracle for FUN_0054c520 (c2s_merc_to_xy)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"reaches": [], "cmds": [], "reach_ret": 0}

    def on_reach(e):
        state["reaches"].append((
            e.mu.reg_read(UC_X86_REG_EAX),
            e.mu.reg_read(UC_X86_REG_EBX),
            e.arg(0), e.arg(1),
        ))
        return state["reach_ret"]

    def on_cmd(e):
        state["cmds"].append((
            e.mu.reg_read(UC_X86_REG_EAX),
            e.mu.reg_read(UC_X86_REG_EBX),
            e.mu.reg_read(UC_X86_REG_EDI),
            e.arg(0), e.arg(1), e.arg(2),
        ))
        return 0x7777

    machine.hook(REACH_CHECK, on_reach, 2)
    machine.hook(MERC_CMD, on_cmd, 3)
    pkt_ptr = machine.alloc(0x20)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, pkt_ptr, cases)
    print(f"FUN_0054c520 (c2s_merc_to_xy): {len(cases)} cases ok")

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
