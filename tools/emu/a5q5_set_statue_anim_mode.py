#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0058d0c0: apply saved Ancient statue animation mode by statue class ID.

    cd tools/emu && .venv/bin/python a5q5_set_statue_anim_mode.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x0058d0c0..0x0058d10f, 80 bytes, custom regcall RET, 1 callee):
- Inputs: EAX = init context ptr ([EAX+4] = object unit ptr),
  EDX = quest state ptr (anStatueMode[0..2] at +0x30, +0x34, +0x38).
- Reads classId = (obj != NULL) ? [obj+4] : -1.
- Dispatches FUN_00624690(obj, mode) (stdcall RET 8):
    classId 0x1da (Korlic) -> mode = [EDX+0x34] (slot 1)
    classId 0x1db (Talic)  -> mode = [EDX+0x30] (slot 0)
    classId 0x1dc (Madawc) -> mode = [EDX+0x38] (slot 2)
    any other classId (or NULL obj) -> no call.

# gaps-runs: 0058d0c0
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
FUNC = 0x0058D0C0
CALLEE = 0x00624690
CALL_LIMIT = 50000

CLAIMS = (
    "swap_korlic_and_talic_slots",
    "swap_talic_and_madawc_slots",
    "skip_madawc_branch",
    "call_on_unknown_class",
    "wrong_mode_base_offset",
)


class CaseFailure(Exception):
    pass


def simulate(obj_present, class_id, modes, obj_ptr, claim=None):
    if not obj_present:
        return []
    m0, m1, m2 = modes
    if claim == "wrong_mode_base_offset":
        m0, m1, m2 = m1, m2, m0
    mapping = {0x1DA: m1, 0x1DB: m0, 0x1DC: m2}
    if claim == "swap_korlic_and_talic_slots":
        mapping[0x1DA], mapping[0x1DB] = m0, m1
    elif claim == "swap_talic_and_madawc_slots":
        mapping[0x1DB], mapping[0x1DC] = m2, m0
    elif claim == "skip_madawc_branch":
        del mapping[0x1DC]
    if class_id in mapping:
        return [(obj_ptr, mapping[class_id])]
    if claim == "call_on_unknown_class":
        return [(obj_ptr, m0)]
    return []


def fixed_cases():
    return [
        (True, 0x1DA, (10, 20, 30)),
        (True, 0x1DB, (11, 22, 33)),
        (True, 0x1DC, (100, 200, 300)),
        (True, 0x1D9, (1, 2, 3)),
        (True, 0x1DD, (4, 5, 6)),
        (False, 0x1DA, (7, 8, 9)),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        obj_present = rng.random() > 0.15
        class_id = rng.choice([0x1DA, 0x1DB, 0x1DC, 0x1D9, 0x1DD, 0, 0xFFFFFFFF])
        modes = tuple(rng.randrange(0, 0x100000000) for _ in range(3))
        cases.append((obj_present, class_id, modes))
    return cases


def verify(machine, calls, ctx_ptr, obj_ptr, qdata_ptr, case, claim=None):
    obj_present, class_id, modes = case
    mu = machine.mu
    machine.view("init_ctx", ctx_ptr).obj = obj_ptr if obj_present else 0
    machine.view("unit", obj_ptr)["class"] = class_id
    qdata = machine.view("quest_data", qdata_ptr)
    qdata.statue_mode_0, qdata.statue_mode_1, qdata.statue_mode_2 = modes
    calls.clear()

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, edx=qdata_ptr, regs={"eax": ctx_ptr}, limit=CALL_LIMIT)

    want = simulate(obj_present, class_id, modes, obj_ptr, claim)
    diffs = []
    if calls != want:
        diffs.append(f"calls={calls} want {want}")
    for r, v in saved.items():
        if mu.reg_read(r) != v:
            diffs.append(f"clobbered reg {r}")
    if mu.reg_read(UC_X86_REG_ESP) != esp0:
        diffs.append(f"ESP={mu.reg_read(UC_X86_REG_ESP):#x} want {esp0:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"EIP={mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, calls, ctx_ptr, obj_ptr, qdata_ptr, cases, claim=None):
    for case in cases:
        verify(machine, calls, ctx_ptr, obj_ptr, qdata_ptr, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_0058d0c0 (a5q5_set_statue_anim_mode)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    calls = []

    def on_callee(e):
        calls.append((e.arg(0), e.arg(1)))
        return 0

    machine.hook(CALLEE, on_callee, 2)
    ctx_ptr = machine.alloc(0x20)
    obj_ptr = machine.alloc(0x20)
    qdata_ptr = machine.alloc(0x60)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, calls, ctx_ptr, obj_ptr, qdata_ptr, cases)
    print(f"FUN_0058d0c0 (a5q5_set_statue_anim_mode): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, calls, ctx_ptr, obj_ptr, qdata_ptr, cases, claim=claim)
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
