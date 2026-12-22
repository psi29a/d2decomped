#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00593fc0: Act 1 Quest 4 Inifuss tree object InitFn 9.

    cd tools/emu && .venv/bin/python a1q4_inifuss_tree_init.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x00593fc0..0x00594012, 83 bytes, fastcall RET, 2 callees):
- Input: ECX = init_ctx ([+0]=game, [+4]=obj).
- Calls quest = FUN_00543640(game, 4).
- If quest != 0: sets byte [qdata+0x47] = 1; if byte [quest+9] == 0 or
  byte [qdata+0x50] != 0, sets dword [qdata+0x58] = 1; calls
  FUN_00624690(obj, [qdata+0x58]).
- If quest == 0: calls FUN_00624690(obj, 2) unless obj != 0 and
  dword [obj+0x10] == 2.

# gaps-runs: 00593fc0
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
FUNC = 0x00593FC0
GET_QUEST = 0x00543640
SET_MODE = 0x00624690
CALL_LIMIT = 50000

CLAIMS = (
    "wrong_quest_id",
    "skip_known_flag",
    "invert_active_check",
    "invert_flag50_check",
    "call_mode2_when_already_2",
    "skip_mode2_on_null_obj",
)


class CaseFailure(Exception):
    pass


def simulate(case, obj_ptr, claim=None):
    game, has_quest, q_active, f50, init_47, init_58, has_obj, obj_mode = case
    qid = 5 if claim == "wrong_quest_id" else 4
    q_calls = [(game, qid)]
    obj = obj_ptr if has_obj else 0
    if has_quest:
        out_47 = init_47 if claim == "skip_known_flag" else 1
        active_cond = (q_active != 0) if claim == "invert_active_check" else (q_active == 0)
        f50_cond = (f50 == 0) if claim == "invert_flag50_check" else (f50 != 0)
        out_58 = 1 if (active_cond or f50_cond) else init_58
        return q_calls, [(obj, out_58)], out_47, out_58
    if obj == 0:
        modes = [] if claim == "skip_mode2_on_null_obj" else [(0, 2)]
    elif obj_mode == 2 and claim != "call_mode2_when_already_2":
        modes = []
    else:
        modes = [(obj, 2)]
    return q_calls, modes, init_47, init_58


def fixed_cases():
    return [
        (0x1001, True, 0, 0, 0, 5, True, 0),
        (0x1002, True, 1, 0, 0, 3, True, 0),
        (0x1003, True, 1, 1, 0, 4, True, 0),
        (0x1004, False, 0, 0, 0, 2, True, 2),
        (0x1005, False, 0, 0, 0, 2, True, 1),
        (0x1006, False, 0, 0, 0, 2, False, 0),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append((
            rng.randrange(0x1000, 0x7FFF0000),
            rng.random() < 0.6,
            rng.choice((0, 1)),
            rng.choice((0, 1)),
            rng.choice((0, 1)),
            rng.randrange(0, 10),
            rng.random() < 0.8,
            rng.choice((0, 1, 2, 3)),
        ))
    return cases


def verify(machine, state, ctx_ptr, quest_ptr, qdata_ptr, obj_ptr, case, claim=None):
    game, has_quest, q_active, f50, init_47, init_58, has_obj, obj_mode = case
    mu = machine.mu
    obj = obj_ptr if has_obj else 0
    ctx = machine.view("init_ctx", ctx_ptr)
    ctx.game, ctx.obj = game, obj
    mu.mem_write(quest_ptr, b"\x00" * 0x20)
    quest = machine.view("quest_record", quest_ptr)
    quest.open, quest.data = q_active, qdata_ptr
    mu.mem_write(qdata_ptr, b"\x00" * 0x60)
    qdata = machine.view("quest_data", qdata_ptr)
    qdata.inifuss_known, qdata.inifuss_respawn = init_47, f50
    qdata.inifuss_mode = init_58
    machine.view("unit", obj_ptr).mode = obj_mode

    state["q_calls"].clear()
    state["modes"].clear()
    state["quest_ret"] = quest_ptr if has_quest else 0

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, ecx=ctx_ptr, limit=CALL_LIMIT)

    want_q, want_m, want_47, want_58 = simulate(case, obj_ptr, claim)
    got_47 = machine.view("quest_data", qdata_ptr).inifuss_known
    got_58 = machine.view("quest_data", qdata_ptr).inifuss_mode
    diffs = []
    if state["q_calls"] != want_q:
        diffs.append(f"q_calls={state['q_calls']} want {want_q}")
    if state["modes"] != want_m:
        diffs.append(f"modes={state['modes']} want {want_m}")
    if got_47 != want_47:
        diffs.append(f"f47={got_47} want {want_47}")
    if got_58 != want_58:
        diffs.append(f"f58={got_58} want {want_58}")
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
    ctx_ptr, quest_ptr, qdata_ptr, obj_ptr = ptrs
    for case in cases:
        verify(machine, state, ctx_ptr, quest_ptr, qdata_ptr, obj_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_00593fc0 (a1q4_inifuss_tree_init)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"q_calls": [], "modes": [], "quest_ret": 0}

    def on_quest(e):
        state["q_calls"].append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return state["quest_ret"]

    def on_mode(e):
        state["modes"].append((e.arg(0), e.arg(1)))
        return 0

    machine.hook(GET_QUEST, on_quest, 0)
    machine.hook(SET_MODE, on_mode, 2)
    ptrs = (machine.alloc(0x20), machine.alloc(0x40), machine.alloc(0x80), machine.alloc(0x40))
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, ptrs, cases)
    print(f"FUN_00593fc0 (a1q4_inifuss_tree_init): {len(cases)} cases ok")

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
