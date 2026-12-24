#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00478e70: Pet/unit hostility predicate.

    cd tools/emu && .venv/bin/python pet_is_hostile_to_unit.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00478e70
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
FUNC = 0x00478E70
PET_HEAD = 0x007BB5BC
MON_ALIGN = 0x00650D70
OWNER_HOSTILE = 0x0047A070
CALL_LIMIT = 50000

CLAIMS = (
    "return_0_on_null",
    "return_1_on_same_owner",
    "skip_tail_call",
    "invert_650d70",
    "allow_non_monster",
    "only_check_head",
)


class CaseFailure(Exception):
    pass


def simulate(case, viewer_ptr, target_ptr, claim=None):
    has_v, v_type, v_id, has_t, t_type, t_id, pets, align_ret, host_ret = case
    if not has_v or not has_t:
        return (0 if claim == "return_0_on_null" else 1), []
    matched_owner = None
    for i, (pid, oid) in enumerate(pets):
        if i > 0 and claim == "only_check_head":
            break
        if pid == t_id:
            matched_owner = oid
            break
    if matched_owner is not None:
        if matched_owner == v_id:
            return (1 if claim == "return_1_on_same_owner" else 0), []
        if claim == "skip_tail_call":
            return 1, []
        return host_ret, [("hostile", v_id, matched_owner)]
    if claim != "allow_non_monster" and (v_type != 1 or t_type != 1):
        return 1, []
    events = [("align", viewer_ptr, target_ptr)]
    aligned = (align_ret == 0) if claim == "invert_650d70" else (align_ret != 0)
    return (0 if aligned else 1), events


def fixed_cases():
    # (has_v, v_type, v_id, has_t, t_type, t_id, [(pid, oid), ...], align_ret, host_ret)
    return [
        (False, 0, 1, True, 1, 10, [], 0, 0),
        (True, 0, 1, False, 1, 10, [], 0, 0),
        (True, 0, 5, True, 1, 20, [(99, 7), (20, 5)], 0, 1),
        (True, 0, 5, True, 1, 20, [(99, 7), (20, 8)], 0, 2),
        (True, 1, 5, True, 1, 30, [(99, 7)], 1, 0),
        (True, 1, 5, True, 1, 30, [(99, 7)], 0, 0),
        (True, 0, 5, True, 1, 30, [(99, 7)], 1, 0),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        n = rng.randint(0, 4)
        pets = [(rng.randint(1, 20), rng.randint(1, 10)) for _ in range(n)]
        cases.append((
            rng.random() > 0.1,
            rng.choice((0, 1, 2)),
            rng.randint(1, 10),
            rng.random() > 0.1,
            rng.choice((0, 1, 2)),
            rng.randint(1, 20),
            pets,
            rng.choice((0, 1)),
            rng.choice((0, 1, 2)),
        ))
    return cases


def verify(machine, state, viewer_ptr, target_ptr, node_base, case, claim=None):
    has_v, v_type, v_id, has_t, t_type, t_id, pets, align_ret, host_ret = case
    mu = machine.mu
    mu.mem_write(viewer_ptr, struct.pack("<IIII", v_type, 0, 0, v_id))
    mu.mem_write(target_ptr, struct.pack("<IIII", t_type, 0, 0, t_id))
    for i, (pid, oid) in enumerate(pets):
        addr = node_base + i * 0x40
        nxt = node_base + (i + 1) * 0x40 if i + 1 < len(pets) else 0
        mu.mem_write(addr, bytes(0x34))
        mu.mem_write(addr + 0x08, struct.pack("<II", pid, oid))
        mu.mem_write(addr + 0x30, struct.pack("<I", nxt))
    mu.mem_write(PET_HEAD, struct.pack("<I", node_base if pets else 0))

    state["events"].clear()
    state["align_ret"] = align_ret
    state["host_ret"] = host_ret

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    ret = machine.call(
        FUNC,
        ecx=viewer_ptr if has_v else 0,
        edx=target_ptr if has_t else 0,
        limit=CALL_LIMIT,
    )

    want_ret, want_events = simulate(case, viewer_ptr, target_ptr, claim)
    diffs = []
    if ret != want_ret:
        diffs.append(f"ret={ret} want {want_ret}")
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


def run_suite(machine, state, viewer_ptr, target_ptr, node_base, cases, claim=None):
    for case in cases:
        verify(machine, state, viewer_ptr, target_ptr, node_base, case, claim)


def main():
    ap = argparse.ArgumentParser(description="Oracle for FUN_00478e70 (pet_is_hostile_to_unit)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    viewer_ptr = machine.alloc(0x40)
    target_ptr = machine.alloc(0x40)
    node_base = machine.alloc(0x200)
    state = {"events": [], "align_ret": 0, "host_ret": 0}

    def on_align(e):
        state["events"].append(("align", e.arg(0), e.arg(1)))
        return state["align_ret"]

    def on_hostile(e):
        state["events"].append((
            "hostile",
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
        ))
        return state["host_ret"]

    machine.hook(MON_ALIGN, on_align, 2)
    machine.hook(OWNER_HOSTILE, on_hostile, 0)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, viewer_ptr, target_ptr, node_base, cases)
    print(f"FUN_00478e70 (pet_is_hostile_to_unit): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, viewer_ptr, target_ptr, node_base, cases, claim=claim)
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
