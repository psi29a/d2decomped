#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005b6d30: Act 3 intro Q39_Callback00_NpcActivate gossip callback.

    cd tools/emu && .venv/bin/python q39_act3_intro_npc_activate.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x005b6d30..0x005b6dcc, 157 bytes, fastcall RET, 2 callees + jump table):
- Input: ECX = quest, EDX = ev_ctx ([+0]=game, [+8]=npc, [+0xc]=player, [+0x14]=msg_list).
- Maps six Act 3 NPCs via jump table at 0x5b6dd0/0x5b6de8:
  0xf5->7, 0xfc->0, 0xfe->2, 0xff->3, 0x108->4, 0x129->7.
- Calls FUN_005723c0(ECX=player, EDX=game, npc_id); if 0, calls
  FUN_00543790(ECX=quest, EDX=msg_list, npc_id, 1 if pclass == match else 0).

# gaps-runs: 005b6d30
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
FUNC = 0x005B6D30
CHECK_SPOKEN = 0x005723C0
ADD_GOSSIP = 0x00543790
CALL_LIMIT = 50000

NPC_MATCH = {
    0xF5: 7,
    0xFC: 0,
    0xFE: 2,
    0xFF: 3,
    0x108: 4,
    0x129: 7,
}

CLAIMS = (
    "skip_npc_129",
    "wrong_class_for_fc",
    "wrong_class_for_fe",
    "wrong_class_for_108",
    "ignore_already_spoken",
    "always_variant_0",
)


class CaseFailure(Exception):
    pass


def simulate(case, player_ptr, claim=None):
    quest, game, has_npc, npc_id, has_player, pclass, msg_list, spoken = case
    nid = npc_id if has_npc else 0xFFFFFFFF
    pc = pclass if has_player else 0xFFFFFFFF
    table = dict(NPC_MATCH)
    if claim == "skip_npc_129":
        table.pop(0x129)
    elif claim == "wrong_class_for_fc":
        table[0xFC] = 1
    elif claim == "wrong_class_for_fe":
        table[0xFE] = 7
    elif claim == "wrong_class_for_108":
        table[0x108] = 5
    if nid not in table:
        return [], []
    p_arg = player_ptr if has_player else 0
    checks = [(p_arg, game, nid)]
    if spoken != 0 and claim != "ignore_already_spoken":
        return checks, []
    variant = 0 if claim == "always_variant_0" else (1 if pc == table[nid] else 0)
    return checks, [(quest, msg_list, nid, variant)]


def fixed_cases():
    # (quest, game, has_npc, npc_id, has_player, pclass, msg_list, spoken)
    return [
        (0x1001, 0x2001, True, 0xFC, True, 0, 0x3001, 0),
        (0x1002, 0x2002, True, 0xFE, True, 2, 0x3002, 0),
        (0x1003, 0x2003, True, 0x108, True, 4, 0x3003, 0),
        (0x1004, 0x2004, True, 0x129, True, 1, 0x3004, 0),
        (0x1005, 0x2005, True, 0xFF, True, 3, 0x3005, 1),
        (0x1006, 0x2006, True, 0xF6, True, 0, 0x3006, 0),
        (0x1007, 0x2007, False, 0xFC, False, 0, 0x3007, 0),
    ]


def build_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    npcs = (0xF4, 0xF5, 0xF6, 0xFC, 0xFD, 0xFE, 0xFF, 0x100, 0x108, 0x128, 0x129, 0x12A)
    while len(cases) < count:
        cases.append((
            rng.randrange(0x1000, 0x7FFF0000),
            rng.randrange(0x1000, 0x7FFF0000),
            rng.random() < 0.9,
            rng.choice(npcs),
            rng.random() < 0.9,
            rng.randrange(0, 8),
            rng.randrange(0x1000, 0x7FFF0000),
            rng.choice((0, 0, 1)),
        ))
    return cases


def verify(machine, state, ptrs, case, claim=None):
    ev_ptr, npc_ptr, player_ptr = ptrs
    quest, game, has_npc, npc_id, has_player, pclass, msg_list, spoken = case
    mu = machine.mu
    mu.mem_write(ev_ptr, b"\x00" * 0x20)
    machine.w32(ev_ptr + 0, game)
    machine.w32(ev_ptr + 8, npc_ptr if has_npc else 0)
    machine.w32(ev_ptr + 0xC, player_ptr if has_player else 0)
    machine.w32(ev_ptr + 0x14, msg_list)
    machine.w32(npc_ptr + 4, npc_id)
    machine.w32(player_ptr + 4, pclass)

    state["checks"].clear()
    state["gossips"].clear()
    state["spoken"] = spoken

    saved = {r: mu.reg_read(r) for r in (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EBP)}
    esp0 = emu.STACK + emu.STACK_SIZE - 0x1000

    machine.call(FUNC, ecx=quest, edx=ev_ptr, limit=CALL_LIMIT)

    want_checks, want_gossips = simulate(case, player_ptr, claim)
    diffs = []
    if state["checks"] != want_checks:
        diffs.append(f"checks={state['checks']} want {want_checks}")
    if state["gossips"] != want_gossips:
        diffs.append(f"gossips={state['gossips']} want {want_gossips}")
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
    ap = argparse.ArgumentParser(description="Oracle for FUN_005b6d30 (q39_act3_intro_npc_activate)")
    ap.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    ap.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    ap.add_argument("--seed", type=int, default=20261222, help="PRNG seed")
    ap.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = ap.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    ptrs = (machine.alloc(0x40), machine.alloc(0x20), machine.alloc(0x20))
    state = {"checks": [], "gossips": [], "spoken": 0}

    def on_check(e):
        state["checks"].append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return state["spoken"]

    def on_gossip(e):
        state["gossips"].append((
            e.mu.reg_read(UC_X86_REG_ECX),
            e.mu.reg_read(UC_X86_REG_EDX),
            e.arg(0), e.arg(1),
        ))
        return 0

    machine.hook(CHECK_SPOKEN, on_check, 1)
    machine.hook(ADD_GOSSIP, on_gossip, 2)
    cases = build_cases(args.count, args.seed)
    run_suite(machine, state, ptrs, cases)
    print(f"FUN_005b6d30 (q39_act3_intro_npc_activate): {len(cases)} cases ok")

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
