#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0058a5b0: Act 5 Quest 3 Drehya Start Outside Town object InitFn 67.

    cd tools/emu && .venv/bin/python a5q3_drehya_start_init.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0058a5b0..0x0058a608, 89 bytes, fastcall RET, 2 callees):
- Input: ECX = init_ctx ([+0]=game, [+4]=obj).
- Queries quest = FUN_00543640(game, 0x21); returns if null or [quest+9]==0.
- Stores [obj+0xc] (or 0xffffffff if obj==0) at [qdata+0xf8].
- If byte [qdata+0xa4] == 0, calls FUN_005417d0(ECX=[quest+4], EDX=obj,
  7, ([qgame+0xa8] + 0x19) & 0xffffffff, 0, 0).

# gaps-runs: 0058a5b0
"""

import argparse
import hashlib
import random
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
FUNC = 0x0058A5B0
GET_QUEST = 0x00543640
SCHED_EV = 0x005417D0
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_quest_id",
    "ignore_quest_active",
    "zero_uid_on_null_obj",
    "invert_flag_a4",
    "wrong_tick_delta",
    "wrong_event_type",
)


class CaseFailure(Exception):
    pass


def simulate(case, obj_ptr, qgame_ptr, claim=None):
    game, has_quest, q_active, has_obj, obj_uid, flag_a4, init_f8, tick = case
    qid = 0x20 if claim == "wrong_quest_id" else 0x21
    q_calls = [(game, qid)]
    if not has_quest:
        return q_calls, [], init_f8
    if q_active == 0 and claim != "ignore_quest_active":
        return q_calls, [], init_f8
    obj = obj_ptr if has_obj else 0
    if obj == 0:
        uid = 0 if claim == "zero_uid_on_null_obj" else 0xFFFFFFFF
    else:
        uid = obj_uid
    cond = (flag_a4 != 0) if claim == "invert_flag_a4" else (flag_a4 == 0)
    if not cond:
        return q_calls, [], uid
    delta = 0x18 if claim == "wrong_tick_delta" else 0x19
    ev_type = 6 if claim == "wrong_event_type" else 7
    return q_calls, [(qgame_ptr, obj, ev_type, (tick + delta) & 0xFFFFFFFF, 0, 0)], uid


def fixed_cases():
    return [
        (0x1001, False, 0, True, 0x11, 0, 0x77, 100),
        (0x1002, True, 0, True, 0x22, 0, 0x88, 200),
        (0x1003, True, 1, True, 0x33, 0, 0x99, 300),
        (0x1004, True, 1, True, 0x44, 1, 0xAA, 400),
        (0x1005, True, 1, False, 0x55, 0, 0xBB, 0xFFFFFFF0),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.randrange(0x1000, 0x7FFF0000),
            rng.random() < 0.8,
            rng.choice((0, 1)),
            rng.random() < 0.8,
            rng.randrange(1, 0x100000),
            rng.choice((0, 1)),
            rng.randrange(0, 0x10000),
            rng.randrange(0, 0x100000000),
        ))
    return cases


def verify(machine, state, ptrs, case, claim=None):
    ctx_ptr, quest_ptr, qdata_ptr, qgame_ptr, obj_ptr = ptrs
    game, has_quest, q_active, has_obj, obj_uid, flag_a4, init_f8, tick = case
    mu = machine.mu
    obj = obj_ptr if has_obj else 0
    ctx = machine.view("init_ctx", ctx_ptr)
    ctx.game, ctx.obj = game, obj
    mu.mem_write(quest_ptr, b"\x00" * 0x20)
    quest = machine.view("quest_record", quest_ptr)
    quest.game, quest.open, quest.data = qgame_ptr, q_active, qdata_ptr
    mu.mem_write(qdata_ptr, b"\x00" * 0x100)
    qdata = machine.view("quest_data", qdata_ptr)
    qdata.drehya_spawn_flag, qdata.drehya_obj_id = flag_a4, init_f8
    machine.view("game", qgame_ptr).frame = tick
    machine.view("unit", obj_ptr).id = obj_uid

    state["q_calls"].clear()
    state["evs"].clear()
    state["quest_ret"] = quest_ptr if has_quest else 0

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, ecx=ctx_ptr, limit=CALL_LIMIT)

    want_q, want_ev, want_f8 = simulate(case, obj_ptr, qgame_ptr, claim)
    got_f8 = machine.view("quest_data", qdata_ptr).drehya_obj_id
    diffs = []
    if state["q_calls"] != want_q:
        diffs.append(f"q_calls={state['q_calls']} want {want_q}")
    if state["evs"] != want_ev:
        diffs.append(f"evs={state['evs']} want {want_ev}")
    if got_f8 != want_f8:
        diffs.append(f"f8={got_f8:#x} want {want_f8:#x}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, ptrs, cases, claim=None):
    for case in cases:
        verify(machine, state, ptrs, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_0058a5b0 (a5q3_drehya_start_init)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"q_calls": [], "evs": [], "quest_ret": 0}

    def on_quest(e):
        state["q_calls"].append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return state["quest_ret"]

    def on_ev(e):
        state["evs"].append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0), e.arg(1), e.arg(2), e.arg(3),
        ))
        return 0

    machine.hook(GET_QUEST, on_quest, 0)
    machine.hook(SCHED_EV, on_ev, 4)
    ptrs = (
        machine.alloc(0x20),
        machine.alloc(0x40),
        machine.alloc(0x120),
        machine.alloc(0xC0),
        machine.alloc(0x40),
    )
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, ptrs, cases)
    print(f"FUN_0058a5b0 (a5q3_drehya_start_init): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, ptrs, cases, claim=claim)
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
