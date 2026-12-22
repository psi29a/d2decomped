#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0054b3e0: C->S 0x23 cursor-to-belt packet handler.

    cd tools/emu && .venv/bin/python c2s_cursor_to_belt.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0054b3e0..0x0054b445, 102 bytes, fastcall RET 8, 2 callees):
- Rejects with 3 when length != 9.
- Calls c2s_check_cursor_item(player, u32 [pkt+1]); returns its non-zero error.
- Calls FUN_0055e9b0(game, player, id, u32 [pkt+5], 0, &out) with out=0.
- Returns 3 when move returns 0 and out != 0, else 0.

# gaps-runs: 0054b3e0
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
FUNC = 0x0054B3E0
CHECK_CURSOR = 0x005490E0
MOVE_BELT = 0x0055E9B0
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_length_check",
    "wrong_item_id_offset",
    "wrong_slot_offset",
    "ignore_check_error",
    "return_3_when_move_ok",
    "return_0_when_out_set",
)


class CaseFailure(Exception):
    pass


def simulate(case, claim=None):
    game, player, pkt, length, check_ret, move_ret, move_out = case
    req_len = 8 if claim == "wrong_length_check" else 9
    if length != req_len:
        return 3, [], []
    item_id = struct.unpack_from("<I", pkt, 2 if claim == "wrong_item_id_offset" else 1)[0]
    slot = struct.unpack_from("<I", pkt, 4 if claim == "wrong_slot_offset" else 5)[0]
    checks = [(player, item_id)]
    if check_ret != 0 and claim != "ignore_check_error":
        return check_ret, checks, []
    moves = [(game, player, item_id, slot, 0, 0)]
    if claim == "return_3_when_move_ok" and move_ret != 0 and move_out != 0:
        return 3, checks, moves
    if move_ret == 0 and move_out != 0 and claim != "return_0_when_out_set":
        return 3, checks, moves
    return 0, checks, moves


def fixed_cases():
    def mk(iid, slot):
        return struct.pack("<BII", 0x23, iid, slot)

    return [
        (0x1001, 0x2001, mk(0x11223344, 3), 8, 0, 1, 0),
        (0x1002, 0x2002, mk(0x55667788, 7), 9, 2, 1, 0),
        (0x1003, 0x2003, mk(0x12345678, 12), 9, 0, 0, 1),
        (0x1004, 0x2004, mk(0x9ABCDEF0, 5), 9, 0, 1, 1),
        (0x1005, 0x2005, mk(0x01020304, 0), 9, 0, 0, 0),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        pkt = bytes(rng.randrange(0, 256) for _ in range(9))
        length = 9 if rng.random() < 0.8 else rng.choice((0, 5, 8, 10, 13))
        cases.append((
            rng.randrange(0x1000, 0x7FFF0000),
            rng.randrange(0x1000, 0x7FFF0000),
            pkt,
            length,
            rng.choice((0, 0, 0, 1, 2, 3)),
            rng.choice((0, 1)),
            rng.choice((0, 1, 2)),
        ))
    return cases


def verify(machine, state, pkt_ptr, case, claim=None):
    game, player, pkt, length, check_ret, move_ret, move_out = case
    mu = machine.mu
    mu.mem_write(pkt_ptr, pkt)
    state["checks"].clear()
    state["moves"].clear()
    state["check_ret"] = check_ret
    state["move_ret"] = move_ret
    state["move_out"] = move_out

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    got = machine.call(FUNC, pkt_ptr, length, ecx=game, edx=player, limit=CALL_LIMIT)

    want_ret, want_checks, want_moves = simulate(case, claim)
    diffs = []
    if got != want_ret:
        diffs.append(f"ret={got} want {want_ret}")
    if state["checks"] != want_checks:
        diffs.append(f"checks={state['checks']} want {want_checks}")
    if state["moves"] != want_moves:
        diffs.append(f"moves={state['moves']} want {want_moves}")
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
    ap = argparse.ArgumentParser(description="Oracle for FUN_0054b3e0 (c2s_cursor_to_belt)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"checks": [], "moves": [], "check_ret": 0, "move_ret": 0, "move_out": 0}

    def on_check(e):
        state["checks"].append((e.arg(0), e.arg(1)))
        return state["check_ret"]

    def on_move(e):
        out_ptr = e.arg(3)
        init_out = e.r32(out_ptr)
        state["moves"].append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0), e.arg(1), e.arg(2), init_out,
        ))
        e.w32(out_ptr, state["move_out"])
        return state["move_ret"]

    machine.hook(CHECK_CURSOR, on_check, 2)
    machine.hook(MOVE_BELT, on_move, 4)
    pkt_ptr = machine.alloc(0x20)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, pkt_ptr, cases)
    print(f"FUN_0054b3e0 (c2s_cursor_to_belt): {len(cases)} cases ok")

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
